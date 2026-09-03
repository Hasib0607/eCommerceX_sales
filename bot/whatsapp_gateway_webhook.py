import hashlib
import json

from bot.config import WHATSAPP_GATEWAY_CHAT_STATE_EVENTS
from bot.utils import normalize_text


SUPPORTED_MEDIA_TYPES = {"image", "video", "document", "audio"}
SUPPORT_KEYWORDS = [
    "login", "password", "otp", "domain", "ssl", "dns",
    "payment issue", "courier issue", "panel issue", "dashboard issue",
    "problem", "issue", "error", "bug", "support",
    "লগইন", "পাসওয়ার্ড", "ডোমেইন", "সমস্যা", "ইস্যু", "এরর", "সাপোর্ট",
]


def extract_whatsapp_gateway_notification(payload: dict):
    body = _message_body(payload)
    raw_message = (
        payload.get("message")
        if isinstance(payload.get("message"), dict)
        else body.get("message")
        if isinstance(body.get("message"), dict)
        else body
    )
    message_key = (
        payload.get("key")
        if isinstance(payload.get("key"), dict)
        else body.get("key")
        if isinstance(body.get("key"), dict)
        else raw_message.get("key")
        if isinstance(raw_message.get("key"), dict)
        else {}
    )
    event = _first_value(payload, body, "event", "type", "name")
    remote_jid = _first_value(payload, body, raw_message, message_key, "remoteJid", "remote_jid", "chatId", "chat_id", "from", "fromJid")
    remote_jid_alt = _first_value(payload, body, raw_message, message_key, "remoteJidAlt", "remote_jid_alt")
    sender_jid = _first_value(payload, body, raw_message, message_key, "senderJid", "sender_jid", "sender", "author", "participant", "participantJid")
    participant_jid = _first_value(payload, body, raw_message, message_key, "participantJid", "participant_jid", "participant")
    participant_jid_alt = _first_value(payload, body, raw_message, message_key, "participantJidAlt", "participant_jid_alt")
    reply_to_jid = _first_value(payload, body, raw_message, message_key, "replyToJid", "reply_to_jid", "to", "toJid")
    message_id = _first_value(payload, body, raw_message, message_key, "messageId", "message_id", "id", "keyId")
    tenant_id = _first_value(payload, body, raw_message, message_key, "tenantId", "tenant_id")
    text = normalize_text(
        _first_value(
            payload,
            body,
            raw_message,
            "text",
            "body",
            "message",
            "caption",
            "conversation",
            "content",
        )
    )
    media = payload.get("media") if isinstance(payload.get("media"), dict) else None
    if media is None and isinstance(body.get("media"), dict):
        media = body.get("media")
    push_name = normalize_text(_first_value(payload, body, raw_message, "pushName", "push_name", "notifyName", "name"))

    transcript = normalize_text(
        payload.get("transcript")
        or payload.get("transcription")
        or (media.get("transcript") if media else "")
        or (media.get("transcription") if media else "")
        or raw_message.get("transcript")
        or raw_message.get("transcription")
        or ""
    )
    transcript_confidence = (
        payload.get("transcriptConfidence")
        or payload.get("transcriptionConfidence")
        or (media.get("transcriptConfidence") if media else None)
        or (media.get("transcriptionConfidence") if media else None)
        or raw_message.get("transcriptConfidence")
        or raw_message.get("transcriptionConfidence")
    )
    is_from_me = _extract_from_me_flag(payload, body, raw_message, message_key)

    media_type = ""
    media_public_url = ""
    media_mimetype = ""
    if media:
        media_type = normalize_text(media.get("type") or "").lower()
        media_public_url = normalize_text(
            media.get("publicUrl")
            or media.get("mediaUrl")
            or media.get("url")
            or ""
        )
        media_mimetype = normalize_text(media.get("mimetype") or "")
        if not text:
            caption = normalize_text(media.get("caption") or "")
            file_name = normalize_text(media.get("fileName") or "")
            if caption:
                text = caption
            elif media_type != "audio":
                text = file_name

    if not media_public_url:
        media_public_url = normalize_text(
            payload.get("mediaUrl")
            or payload.get("publicUrl")
            or raw_message.get("mediaUrl")
            or raw_message.get("publicUrl")
            or ""
        )

    if not text and transcript:
        text = transcript

    # Detect edited messages — gateways signal edits in various ways
    is_edited = bool(
        payload.get("isEdit")
        or payload.get("is_edit")
        or payload.get("editedMessage")
        or payload.get("edited_message")
        or payload.get("isEdited")
        or payload.get("is_edited")
        or (isinstance(raw_message, dict) and (
            raw_message.get("isEdit")
            or raw_message.get("editedMessage")
            or raw_message.get("isEdited")
        ))
        or str(payload.get("type") or "").lower() in {"edit", "editedmessage", "edited_message"}
    )

    return {
        "event": event,
        "tenant_id": tenant_id,
        "remote_jid": remote_jid,
        "remote_jid_alt": remote_jid_alt,
        "sender_jid": sender_jid,
        "participant_jid": participant_jid,
        "participant_jid_alt": participant_jid_alt,
        "reply_to_jid": reply_to_jid,
        "message_id": message_id,
        "text": text,
        "timestamp": payload.get("timestamp"),
        "push_name": push_name,
        "media": media,
        "media_type": media_type if media_type in SUPPORTED_MEDIA_TYPES else "",
        "media_public_url": media_public_url,
        "media_mimetype": media_mimetype,
        "transcript": transcript,
        "transcript_confidence": transcript_confidence,
        "is_from_me": is_from_me,
        "is_edited": is_edited,
        "is_group": str(remote_jid).endswith("@g.us"),
        "raw": payload,
    }


def jid_to_session_id(jid: str):
    raw = str(jid or "").strip()
    if not raw:
        return ""
    for suffix in ("@s.whatsapp.net", "@c.us", "@g.us", "@lid"):
        if raw.endswith(suffix):
            return raw[: -len(suffix)]
    return raw


def _message_body(payload: dict) -> dict:
    for key in ("data", "payload", "message", "messages"):
        value = payload.get(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value[0]
    return {}


def _coerce_bool_flag(value) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y"}:
            return True
        if normalized in {"0", "false", "no", "n"}:
            return False
    return bool(value)


def _extract_from_me_flag(*sources: dict) -> bool:
    keys = (
        "fromMe",
        "from_me",
        "isFromMe",
        "is_from_me",
        "selfMessage",
        "self_message",
    )
    nested_keys = ("key", "messageKey", "message_key")
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in keys:
            parsed = _coerce_bool_flag(source.get(key))
            if parsed is not None:
                return parsed
        for nested_key in nested_keys:
            nested = source.get(nested_key)
            if not isinstance(nested, dict):
                continue
            for key in keys:
                parsed = _coerce_bool_flag(nested.get(key))
                if parsed is not None:
                    return parsed
    return False


def _first_value(*sources_and_keys):
    sources = [source for source in sources_and_keys if isinstance(source, dict)]
    keys = [key for key in sources_and_keys if isinstance(key, str)]
    for source in sources:
        for key in keys:
            value = source.get(key)
            if value is not None and not isinstance(value, dict):
                text = str(value).strip()
                if text:
                    return text
    return ""


def is_supported_gateway_event(payload: dict) -> bool:
    body = _message_body(payload)
    event = normalize_text(_first_value(payload, body, "event", "type", "name")).lower()
    if event in {
        "whatsapp.incoming_message",
        "whatsapp.message",
        "incoming_message",
        "message",
        "messages.upsert",
        "message.received",
        "message_received",
    }:
        return True
    if event and any(marker in event for marker in ("incoming", "message", "upsert")):
        return True
    return bool(
        _first_value(payload, body, "remoteJid", "chatId", "from", "senderJid")
        and (
            _first_value(payload, body, "text", "body", "message", "caption", "conversation", "content")
            or isinstance(payload.get("media"), dict)
            or isinstance(body.get("media"), dict)
        )
    )



def is_call_gateway_event(payload: dict) -> bool:
    return (payload.get("event") or "").strip() == "whatsapp.call"


def extract_whatsapp_gateway_call(payload: dict) -> dict:
    remote_jid = payload.get("remoteJid") or ""
    remote_jid_alt = payload.get("remoteJidAlt") or ""
    sender_jid = payload.get("senderJid") or ""
    participant_jid = payload.get("participantJid") or ""
    participant_jid_alt = payload.get("participantJidAlt") or ""
    reply_to_jid = payload.get("replyToJid") or ""
    call_status = normalize_text(
        payload.get("callStatus")
        or payload.get("status")
        or ""
    ).lower()
    call_id = normalize_text(payload.get("callId") or payload.get("messageId") or "")

    return {
        "event": payload.get("event") or "",
        "tenant_id": payload.get("tenantId") or "",
        "remote_jid": remote_jid,
        "remote_jid_alt": remote_jid_alt,
        "sender_jid": sender_jid,
        "participant_jid": participant_jid,
        "participant_jid_alt": participant_jid_alt,
        "reply_to_jid": reply_to_jid,
        "call_id": call_id,
        "call_status": call_status,
        "is_video": bool(payload.get("isVideo")),
        "is_group": bool(payload.get("isGroup")) or str(remote_jid).endswith("@g.us"),
        "timestamp": payload.get("timestamp"),
        "raw": payload,
    }


def _chat_state_event_allowlist() -> set[str]:
    raw = (WHATSAPP_GATEWAY_CHAT_STATE_EVENTS or "").strip()
    if not raw:
        return set()
    return {x.strip() for x in raw.split(",") if x.strip()}


def is_chat_state_gateway_event(payload: dict) -> bool:
    ev = (payload.get("event") or "").strip()
    return bool(ev and ev in _chat_state_event_allowlist())


def extract_chat_state_for_realtime(payload: dict) -> dict:
    """Normalize typing / presence payloads for operator realtime feed."""
    remote = str(payload.get("remoteJid") or payload.get("remote_jid") or "").strip()
    session_id = jid_to_session_id(remote)

    raw_state = (
        payload.get("presence")
        or payload.get("chatState")
        or payload.get("chat_state")
        or payload.get("status")
        or ""
    )
    if not raw_state and payload.get("state") is not None:
        raw_state = payload.get("state")
    if isinstance(raw_state, dict):
        raw_state = raw_state.get("status") or raw_state.get("type") or raw_state.get("state") or ""

    ps = normalize_text(str(raw_state)).lower()

    composing = ps in ("composing", "typing", "text")
    recording = ps in ("recording", "audio")

    return {
        "session_id": session_id,
        "remote_jid": remote,
        "raw_presence": ps,
        "composing": bool(composing),
        "recording": bool(recording),
        "event": payload.get("event"),
    }


def guess_bot_type_from_text(text: str, existing_bot_type: str = ""):
    if existing_bot_type in {"sales", "support"}:
        return existing_bot_type

    lower_text = (text or "").strip().lower()
    for keyword in SUPPORT_KEYWORDS:
        if keyword in lower_text:
            return "support"
    return "sales"


def build_gateway_webhook_key(payload: dict) -> str:
    body = _message_body(payload)
    event = _first_value(payload, body, "event", "type", "name")
    remote_jid = _first_value(payload, body, "remoteJid", "remote_jid", "chatId", "chat_id", "from", "fromJid")
    message_id = _first_value(payload, body, "messageId", "message_id", "id", "keyId")

    if message_id:
        return f"{event}:{remote_jid}:{message_id}"

    payload_fingerprint = hashlib.sha256(
        json.dumps(payload or {}, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:24]
    return f"{event}:{remote_jid}:{payload_fingerprint}"
