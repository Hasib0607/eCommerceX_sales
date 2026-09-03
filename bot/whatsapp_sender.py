import uuid
from datetime import datetime
import math
import time

import requests

from bot.config import (
    WHATSAPP_ADAPTER_MODE,
    WHATSAPP_PROVIDER_NAME,
    WHATSAPP_DEFAULT_COUNTRY_CODE,
    WHATSAPP_GATEWAY_BASE_URL,
    WHATSAPP_GATEWAY_API_SECRET,
    WHATSAPP_GATEWAY_REQUEST_TIMEOUT,
    WHATSAPP_GATEWAY_TYPING_ENABLED,
    WHATSAPP_GATEWAY_TYPING_PATH,
    WHATSAPP_GATEWAY_READ_ENABLED,
    WHATSAPP_GATEWAY_READ_PATH,
    HUMAN_REPLY_SIMULATION_ENABLED,
    HUMAN_REPLY_MIN_DELAY_SECONDS,
    HUMAN_REPLY_MAX_DELAY_SECONDS,
    HUMAN_TYPING_WORDS_PER_MINUTE,
    HUMAN_REPLY_THINKING_BUFFER_SECONDS,
)
from bot.outbound_dispatcher import (
    get_outbound_message_by_id,
    get_outbound_messages,
    update_outbound_status,
)
from bot.memory import (
    append_sales_history_message,
    append_support_history_message,
    delete_history_message_by_id,
)
from bot.lead_manager import get_lead_by_session
from bot.realtime_events import emit_realtime_event
from bot.utils import format_whatsapp_outbound_message_text, normalize_text
from bot.whatsapp_tenant_guard import require_allowed_whatsapp_gateway_tenant_id


def normalize_phone_or_session_id(session_id: str) -> str:
    raw = str(session_id or "").strip()
    if not raw:
        return raw

    digits_only = "".join(ch for ch in raw if ch.isdigit())
    if not digits_only:
        return raw
    if digits_only.startswith(WHATSAPP_DEFAULT_COUNTRY_CODE):
        return digits_only
    if digits_only.startswith("0"):
        return f"{WHATSAPP_DEFAULT_COUNTRY_CODE}{digits_only[1:]}"
    return digits_only


def _gateway_recipient(
    session_id: str,
    *,
    gateway_tenant_id: str = "",
    require_tenant: bool = False,
) -> dict:
    lead = get_lead_by_session(str(session_id or "").strip()) or {}
    recipient: dict = {}
    tenant_id = normalize_text(gateway_tenant_id or lead.get("whatsapp_gateway_tenant_id") or "")
    if require_tenant and not tenant_id:
        raise ValueError("gateway_tenant_id is required; refusing tenantless WhatsApp send")
    if tenant_id:
        tenant_id = require_allowed_whatsapp_gateway_tenant_id(tenant_id)
        recipient["tenantId"] = tenant_id
        recipient["tenant_id"] = tenant_id
        recipient["gateway_tenant_id"] = tenant_id
    for field in (
        "whatsapp_reply_to_jid",
        "whatsapp_remote_jid_alt",
        "whatsapp_remote_jid",
        "whatsapp_sender_jid",
    ):
        jid = normalize_text(lead.get(field) or "")
        if "@" in jid:
            recipient["replyToJid"] = jid
            return recipient

    recipient["phoneNumber"] = normalize_phone_or_session_id(session_id)
    return recipient


def build_mock_provider_response(outbound_message: dict):
    return {
        "success": True,
        "provider": WHATSAPP_PROVIDER_NAME,
        "provider_message_id": f"mock_{uuid.uuid4().hex[:16]}",
        "raw_response": {
            "mode": "mock",
            "sent_at": datetime.utcnow().isoformat(),
            "outbound_id": outbound_message["id"],
        },
    }


def send_via_mock(outbound_message: dict):
    return build_mock_provider_response(outbound_message)


def _message_text_for_human_delay(outbound_message: dict) -> str:
    return (outbound_message.get("message_text") or "").strip()


def send_whatsapp_gateway_typing(session_id: str, composing: bool) -> dict:
    """
    Ask the WhatsApp gateway to show or hide the typing indicator for this chat.
    Gateway contract (tune in your service if different): POST JSON
      { phoneNumber|replyToJid, composing: true|false }
    """
    if not WHATSAPP_GATEWAY_TYPING_ENABLED or not WHATSAPP_GATEWAY_BASE_URL:
        return {"success": False, "skipped": True, "reason": "typing not configured"}

    path = WHATSAPP_GATEWAY_TYPING_PATH or "/api/messages/typing"
    if not path.startswith("/"):
        path = "/" + path
    url = f"{WHATSAPP_GATEWAY_BASE_URL.rstrip('/')}{path}"

    try:
        response = requests.post(
            url,
            json={
                **_gateway_recipient(session_id),
                "composing": bool(composing),
            },
            headers=_gateway_headers(),
            timeout=min(WHATSAPP_GATEWAY_REQUEST_TIMEOUT, 15),
        )
        ok = response.ok
        try:
            body = response.json()
        except Exception:
            body = {"raw": (response.text or "")[:500]}
        return {
            "success": ok,
            "http_status": response.status_code,
            "composing": composing,
            "response": body,
        }
    except Exception as exc:
        return {"success": False, "error": str(exc), "composing": composing}


def maybe_mark_whatsapp_inbound_read(
    session_id: str,
    message_id: str | None,
    *,
    remote_jid: str = "",
) -> dict:
    """
    Ask the gateway to mark the customer's inbound message as read (blue ticks).
    Default JSON body (override gateway if yours differs):
      { phoneNumber, messageId, remoteJid? }
    """
    mid = normalize_text(str(message_id or ""))
    if not mid:
        return {"success": False, "skipped": True, "reason": "no_message_id"}
    if (WHATSAPP_ADAPTER_MODE or "").strip().lower() == "mock":
        return {"success": False, "skipped": True, "reason": "mock_adapter"}
    if not WHATSAPP_GATEWAY_READ_ENABLED or not WHATSAPP_GATEWAY_BASE_URL:
        return {"success": False, "skipped": True, "reason": "read_receipt not configured"}

    path = WHATSAPP_GATEWAY_READ_PATH or "/api/messages/read"
    if not path.startswith("/"):
        path = "/" + path
    url = f"{WHATSAPP_GATEWAY_BASE_URL.rstrip('/')}{path}"

    body: dict = {**_gateway_recipient(session_id), "messageId": mid}
    rj = normalize_text(remote_jid)
    if rj:
        body["remoteJid"] = rj

    try:
        response = requests.post(
            url,
            json=body,
            headers=_gateway_headers(),
            timeout=min(WHATSAPP_GATEWAY_REQUEST_TIMEOUT, 15),
        )
        ok = response.ok
        try:
            resp_body = response.json()
        except Exception:
            resp_body = {"raw": (response.text or "")[:500]}
        if not ok:
            print(
                f"[whatsapp_gateway] mark read failed http={response.status_code} "
                f"messageId={mid!r} body={resp_body!r}"
            )
        return {
            "success": ok,
            "http_status": response.status_code,
            "message_id": mid,
            "response": resp_body,
        }
    except Exception as exc:
        print(f"[whatsapp_gateway] mark read error messageId={mid!r}: {exc}")
        return {"success": False, "error": str(exc), "message_id": mid}


def _compute_human_reply_delay_seconds(outbound_message: dict) -> float:
    text = _message_text_for_human_delay(outbound_message)
    if not text:
        return max(0.0, HUMAN_REPLY_MIN_DELAY_SECONDS)

    words = len([word for word in text.split() if word.strip()])
    chars = len(text)
    words_per_second = max(HUMAN_TYPING_WORDS_PER_MINUTE / 60.0, 0.1)
    estimated_seconds = (words / words_per_second) + HUMAN_REPLY_THINKING_BUFFER_SECONDS

    if words <= 4 or chars <= 24:
        estimated_seconds = max(estimated_seconds * 0.45, HUMAN_REPLY_MIN_DELAY_SECONDS)
    elif words <= 12 or chars <= 80:
        estimated_seconds = max(estimated_seconds * 0.7, HUMAN_REPLY_MIN_DELAY_SECONDS + 0.6)
    else:
        estimated_seconds = max(estimated_seconds * 0.78, chars / 65.0)

    return max(
        HUMAN_REPLY_MIN_DELAY_SECONDS,
        min(HUMAN_REPLY_MAX_DELAY_SECONDS, estimated_seconds),
    )


def apply_human_reply_simulation(outbound_message: dict):
    if not HUMAN_REPLY_SIMULATION_ENABLED:
        return {
            "enabled": False,
            "delay_seconds": 0,
            "typing_sent": False,
            "typing_start": None,
            "typing_stop": None,
        }

    delay_seconds = _compute_human_reply_delay_seconds(outbound_message)
    session_id = str(outbound_message.get("session_id") or "").strip()
    typing_start = None
    typing_stop = None
    typing_sent = False

    if delay_seconds > 0 and session_id and WHATSAPP_GATEWAY_TYPING_ENABLED:
        typing_start = send_whatsapp_gateway_typing(session_id, True)
        typing_sent = bool(typing_start.get("success"))

        # Keep “typing” visible for most of the delay, then clear before sending text.
        lead_seconds = max(0.0, float(delay_seconds) - 0.35)
        if lead_seconds > 0:
            time.sleep(lead_seconds)
        typing_stop = send_whatsapp_gateway_typing(session_id, False)
        time.sleep(min(0.2, max(0.0, float(delay_seconds) - lead_seconds)))
    elif delay_seconds > 0:
        time.sleep(delay_seconds)

    return {
        "enabled": True,
        "delay_seconds": round(delay_seconds, 2),
        "typing_sent": typing_sent,
        "typing_start": typing_start,
        "typing_stop": typing_stop,
    }


def _gateway_headers():
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if WHATSAPP_GATEWAY_API_SECRET:
        headers["x-api-secret"] = WHATSAPP_GATEWAY_API_SECRET
        headers["Authorization"] = f"Bearer {WHATSAPP_GATEWAY_API_SECRET}"
    return headers


def _validate_whatsapp_gateway_config():
    missing = []
    if not WHATSAPP_GATEWAY_BASE_URL:
        missing.append("WHATSAPP_GATEWAY_BASE_URL")
    if missing:
        raise ValueError(f"Missing WhatsApp gateway config: {', '.join(missing)}")


def send_via_whatsapp_gateway_text(outbound_message: dict):
    payload = {
        **_gateway_recipient(
            outbound_message.get("session_id"),
            gateway_tenant_id=outbound_message.get("gateway_tenant_id") or "",
            require_tenant=True,
        ),
        "message": outbound_message.get("message_text", ""),
    }
    _validate_whatsapp_gateway_config()
    response = requests.post(
        f"{WHATSAPP_GATEWAY_BASE_URL}/api/messages/send",
        json=payload,
        headers=_gateway_headers(),
        timeout=WHATSAPP_GATEWAY_REQUEST_TIMEOUT,
    )

    try:
        response_json = response.json()
    except Exception:
        response_json = {"raw_text": response.text}

    if response.ok:
        print(
            f"[whatsapp_gateway] text sent http={response.status_code} "
            f"recipient={payload.get('replyToJid') or payload.get('phoneNumber')!r}",
            flush=True,
        )
        return {
            "success": True,
            "provider": "whatsapp_gateway",
            "provider_message_id": response_json.get("messageId") or response_json.get("id") or "",
            "raw_response": response_json,
        }
    print(
        f"[whatsapp_gateway] text send failed http={response.status_code} "
        f"recipient={payload.get('replyToJid') or payload.get('phoneNumber')!r} body={response_json!r}",
        flush=True,
    )
    return {
        "success": False,
        "provider": "whatsapp_gateway",
        "error": f"WhatsApp gateway text send failed with status {response.status_code}",
        "raw_response": response_json,
    }


def send_via_whatsapp_gateway_media(outbound_message: dict):
    image_url = (outbound_message.get("image_url") or "").strip()
    if not image_url:
        return {
            "success": False,
            "provider": "whatsapp_gateway",
            "error": "image_url is required for gateway media outbound messages",
        }

    media_type = (outbound_message.get("message_type") or "image").strip().lower()
    if media_type not in {"image", "document", "audio"}:
        return {
            "success": False,
            "provider": "whatsapp_gateway",
            "error": f"Unsupported gateway media type: {media_type}",
        }

    payload = {
            **_gateway_recipient(
                outbound_message.get("session_id"),
                gateway_tenant_id=outbound_message.get("gateway_tenant_id") or "",
                require_tenant=True,
            ),
            "mediaType": media_type,
            "mediaUrl": image_url,
            "caption": outbound_message.get("message_text", ""),
    }
    _validate_whatsapp_gateway_config()
    response = requests.post(
        f"{WHATSAPP_GATEWAY_BASE_URL}/api/messages/send-media",
        json=payload,
        headers=_gateway_headers(),
        timeout=WHATSAPP_GATEWAY_REQUEST_TIMEOUT,
    )

    try:
        response_json = response.json()
    except Exception:
        response_json = {"raw_text": response.text}

    if response.ok:
        print(
            f"[whatsapp_gateway] media sent http={response.status_code} "
            f"recipient={payload.get('replyToJid') or payload.get('phoneNumber')!r} mediaType={media_type!r}",
            flush=True,
        )
        return {
            "success": True,
            "provider": "whatsapp_gateway",
            "provider_message_id": response_json.get("messageId") or response_json.get("id") or "",
            "raw_response": response_json,
        }
    print(
        f"[whatsapp_gateway] media send failed http={response.status_code} "
        f"recipient={payload.get('replyToJid') or payload.get('phoneNumber')!r} mediaType={media_type!r} body={response_json!r}",
        flush=True,
    )
    return {
        "success": False,
        "provider": "whatsapp_gateway",
        "error": f"WhatsApp gateway media send failed with status {response.status_code}",
        "raw_response": response_json,
    }


def send_via_whatsapp_gateway(outbound_message: dict):
    message_type = (outbound_message.get("message_type") or "").strip().lower()
    if message_type == "text":
        return send_via_whatsapp_gateway_text(outbound_message)
    if message_type in {"image", "document", "audio"}:
        return send_via_whatsapp_gateway_media(outbound_message)
    return {
        "success": False,
        "provider": "whatsapp_gateway",
        "error": f"Unsupported message_type for WhatsApp gateway: {message_type}",
    }


def send_outbound_message(outbound_message: dict):
    if not outbound_message:
        raise ValueError("Outbound message is required")

    status = (outbound_message.get("status") or "").strip().lower()
    if status != "queued":
        raise ValueError("Only queued outbound messages can be sent")

    if WHATSAPP_ADAPTER_MODE == "whatsapp_gateway":
        require_allowed_whatsapp_gateway_tenant_id(outbound_message.get("gateway_tenant_id") or "")

    msg = outbound_message.get("message_text")
    if msg is not None and str(msg).strip():
        outbound_message["message_text"] = format_whatsapp_outbound_message_text(str(msg))

    payload_preview = {
        "to": normalize_phone_or_session_id(outbound_message.get("session_id")),
        "message_type": outbound_message.get("message_type"),
        "message_text": outbound_message.get("message_text"),
        "image_url": outbound_message.get("image_url"),
        "source_type": outbound_message.get("source_type"),
        "source_id": outbound_message.get("source_id"),
        "gateway_tenant_id": outbound_message.get("gateway_tenant_id"),
    }

    human_simulation = apply_human_reply_simulation(outbound_message)

    if WHATSAPP_ADAPTER_MODE == "mock":
        result = send_via_mock(outbound_message)
    elif WHATSAPP_ADAPTER_MODE == "whatsapp_gateway":
        result = send_via_whatsapp_gateway(outbound_message)
    else:
        raise ValueError(f"Unsupported WHATSAPP_ADAPTER_MODE: {WHATSAPP_ADAPTER_MODE}")

    result["payload_preview"] = payload_preview
    result["human_simulation"] = human_simulation
    return result


def dispatch_one_outbound(outbound_id: int):
    outbound_message = get_outbound_message_by_id(outbound_id)
    if not outbound_message:
        return {
            "success": False,
            "error": "Outbound message not found",
            "outbound_id": outbound_id,
        }

    try:
        update_outbound_status(outbound_id, "processing")
        result = send_outbound_message(outbound_message)

        if result.get("success"):
            update_outbound_status(
                outbound_id=outbound_id,
                status="sent",
                provider_message_id=result.get("provider_message_id", ""),
            )

            bot_type = (outbound_message.get("bot_type") or "sales").strip().lower()
            message_text = (outbound_message.get("message_text") or "").strip()
            source_type = (outbound_message.get("source_type") or "").strip().lower()
            source_id = outbound_message.get("source_id")
            role = "agent" if source_type == "manual" else "assistant"

            if message_text:
                should_append_history = not (source_type == "auto" and source_id)
                if should_append_history:
                    if bot_type == "support":
                        append_support_history_message(outbound_message.get("session_id"), role, message_text)
                    else:
                        append_sales_history_message(outbound_message.get("session_id"), role, message_text)

                emit_realtime_event(
                    "message.sent",
                    session_id=outbound_message.get("session_id"),
                    data={
                        "id": source_id if source_id else f"outbound-{outbound_id}",
                        "message_id": source_id if source_id else None,
                        "role": role,
                        "content": message_text,
                        "created_at": datetime.utcnow().isoformat(),
                    },
                )

            return {
                "success": True,
                "outbound_id": outbound_id,
                "provider_message_id": result.get("provider_message_id"),
                "provider": result.get("provider"),
                "payload_preview": result.get("payload_preview"),
                "raw_response": result.get("raw_response"),
            }

        update_outbound_status(
            outbound_id=outbound_id,
            status="failed",
            error_message=result.get("error", "Unknown send error"),
        )
        if (outbound_message.get("source_type") or "").strip().lower() == "auto" and outbound_message.get("source_id"):
            delete_history_message_by_id(outbound_message.get("source_id"))

        return {
            "success": False,
            "outbound_id": outbound_id,
            "error": result.get("error", "Unknown send error"),
            "raw_response": result.get("raw_response"),
        }

    except Exception as e:
        update_outbound_status(
            outbound_id=outbound_id,
            status="failed",
            error_message=str(e),
        )
        if (outbound_message.get("source_type") or "").strip().lower() == "auto" and outbound_message.get("source_id"):
            delete_history_message_by_id(outbound_message.get("source_id"))
        return {
            "success": False,
            "outbound_id": outbound_id,
            "error": str(e),
        }


def dispatch_bulk_queued_outbound(limit: int = 20):
    queued_items = get_outbound_messages(status="queued")
    results = []
    count = 0
    for item in queued_items:
        if count >= limit:
            break
        results.append(dispatch_one_outbound(item["id"]))
        count += 1
    return results


def adapter_info():
    return {
        "mode": WHATSAPP_ADAPTER_MODE,
        "provider_name": WHATSAPP_PROVIDER_NAME,
        "default_country_code": WHATSAPP_DEFAULT_COUNTRY_CODE,
        "whatsapp_gateway_base_url": WHATSAPP_GATEWAY_BASE_URL,
        "whatsapp_gateway_session_mode": "connected_session",
        "whatsapp_gateway_secret_configured": bool(WHATSAPP_GATEWAY_API_SECRET),
        "whatsapp_gateway_typing_enabled": WHATSAPP_GATEWAY_TYPING_ENABLED,
        "whatsapp_gateway_typing_path": WHATSAPP_GATEWAY_TYPING_PATH,
        "whatsapp_gateway_read_enabled": WHATSAPP_GATEWAY_READ_ENABLED,
        "whatsapp_gateway_read_path": WHATSAPP_GATEWAY_READ_PATH,
    }
