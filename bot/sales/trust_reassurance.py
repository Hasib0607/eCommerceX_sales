from __future__ import annotations

import re

from bot.config import (
    EBITANS_ABOUT_PAGE_URL,
    EBITANS_DBID_CERTIFICATE_PUBLIC_URL,
    EBITANS_INVESTOR_NOTE,
    EBITANS_ICT_PORTFOLIO_NOTE,
    EBITANS_TRADE_LICENSE_PUBLIC_URL,
)
from bot.memory import append_sales_history_message, get_sales_history_records
from bot.outbound_dispatcher import queue_outbound_message
from bot.sales_content_library import find_relevant_sales_content
from bot.sales.overview_reply import looks_like_payment_topic_denial
from bot.utils import normalize_text
from bot.whatsapp_sender import dispatch_one_outbound


TRUST_MARKERS = [
    normalize_text(EBITANS_ABOUT_PAGE_URL).lower(),
    "trade license",
    "dbid",
    "bylc",
    "ict ministry",
    "portfolio company",
]


TRUST_FOLLOWUP_OPENERS = {
    "live": [
        "আপনার concern টা একদম understandable 🙂 decision নেওয়ার আগে verify করে নিতে চাওয়া খুবই natural।",
        "ভরসার জায়গাটা clear করে নেওয়া জরুরি, এটা আমি বুঝতে পারছি 🙂",
        "এই point-এ একটু comfortable feel করা খুব important, বিশেষ করে online payment-এর আগে 🙂",
    ],
    "1h": [
        "একটু follow-up করে জানাচ্ছি 🙂 trust sideটা clear করতে চাইলে আগে কিছু official তথ্য দেখে নিতে পারেন।",
        "আপনার confidence-এর জন্য কয়েকটা official reference রেখে দিচ্ছি 🙂",
        "চাইলে decision-এর আগে এই verified info গুলো দেখে নিতে পারেন 🙂",
    ],
    "1d": [
        "আবার short করে জানাচ্ছি 🙂 আগে verification sideটা দেখে নিলে decision নিতে অনেক easy হবে।",
        "Comfortable feel করার জন্য কয়েকটা reliable reference দেখে নিতে পারেন 🙂",
        "ভরসার জায়গাটা clear করতে এই info গুলো helpful হবে 🙂",
    ],
    "1w": [
        "শেষবার gentle reminder দিচ্ছি 🙂 যদি এখনও decision নেননি, আগে এই verified info গুলো দেখে নিতে পারেন।",
        "Last follow-up হিসেবে এই trusted reference গুলো রেখে দিলাম 🙂",
        "Website নেওয়ার plan থাকলে decision-এর আগে এই official info গুলো একবার দেখে নিতে পারেন 🙂",
    ],
}


EXPLICIT_TRUST_MARKERS = [
    "trust", "ভরসা", "বিশ্বাস", "proof", "প্রমাণ", "fake", "scam",
    "verification", "verify", "verified", "license", "লাইসেন্স", "dbid",
    "real client", "client link",
]


def _has_explicit_trust_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(marker in text for marker in EXPLICIT_TRUST_MARKERS)


def _requested_certificate_asset(user_message: str) -> tuple[str, str] | None:
    text = normalize_text(user_message).lower()
    if not text:
        return None
    if "dbid" in text:
        return ("DBID certificate", EBITANS_DBID_CERTIFICATE_PUBLIC_URL)
    if any(marker in text for marker in ["trade license", "ট্রেড লাইসেন্স", "লাইসেন্স", "license", "certificate", "সার্টিফিকেট"]):
        return ("Trade License", EBITANS_TRADE_LICENSE_PUBLIC_URL)
    return None

URL_PATTERN = re.compile(r"https?://[^\s)>\]]+")


def _pick_variant(options: list[str], seed_text: str) -> str:
    if not options:
        return ""
    seed = sum(ord(ch) for ch in normalize_text(seed_text))
    return options[seed % len(options)]


def _non_empty_lines(lines: list[str]) -> list[str]:
    return [line.strip() for line in lines if normalize_text(line)]


def infer_sales_proof_need(user_message: str, memory: dict | None = None) -> dict:
    text = normalize_text(user_message).lower()
    memory = memory or {}
    last_objection = normalize_text(memory.get("last_objection") or "").lower()
    last_intent = normalize_text(memory.get("last_intent") or "").lower()
    intent_signals = {
        item.strip().lower()
        for item in normalize_text(memory.get("intent_signals") or "").split(",")
        if item.strip()
    }

    if looks_like_payment_topic_denial(user_message):
        return {"objection_type": "", "feature_tag": "", "preferred_types": []}

    objection_type = ""
    feature_tag = ""
    preferred_types: list[str] = []

    if (
        last_objection == "trust"
        or "trust_proof" in intent_signals
        or any(marker in text for marker in ["ভরসা", "বিশ্বাস", "proof", "fake", "scam", "live client", "client link"])
    ):
        objection_type = "trust"
        preferred_types = ["success_story", "live_client"]
    elif last_objection == "technical" or any(
        marker in text for marker in ["admin", "manage", "coding", "technical", "কোড", "ম্যানেজ", "নিজে"]
    ):
        objection_type = "technical"
        feature_tag = "admin_panel"
        preferred_types = ["admin_demo", "feature_video"]
    elif last_objection == "feature" or any(
        marker in text for marker in ["courier", "delivery", "pathao", "steadfast", "রেডএক্স", "কুরিয়ার"]
    ):
        objection_type = "feature"
        feature_tag = "courier"
        preferred_types = ["feature_video", "admin_demo"]
    elif any(marker in text for marker in ["payment", "online payment", "ssl", "bkash", "nagad", "merchant", "পেমেন্ট"]):
        feature_tag = "payment"
        preferred_types = ["feature_video", "admin_demo"]
    elif any(marker in text for marker in ["design", "demo", "theme", "custom", "কাস্টম", "ডিজাইন"]):
        feature_tag = "design"
        preferred_types = ["feature_video", "live_client"]
    elif last_intent == "demo" or "demo" in intent_signals:
        preferred_types = ["live_client", "feature_video"]

    return {
        "objection_type": objection_type,
        "feature_tag": feature_tag,
        "preferred_types": preferred_types,
    }


def _extract_recent_shared_urls(session_id: str, limit: int = 20) -> list[str]:
    urls: list[str] = []
    for item in get_sales_history_records(session_id, limit=limit):
        if normalize_text(item.get("role") or "").lower() != "assistant":
            continue
        content = normalize_text(item.get("content") or "")
        urls.extend(URL_PATTERN.findall(content))
    deduped: list[str] = []
    seen: set[str] = set()
    for url in urls:
        key = normalize_text(url).rstrip("/").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(url)
    return deduped


def _collect_dynamic_proof_items(
    user_message: str,
    memory: dict | None = None,
    limit: int = 2,
    session_id: str = "",
) -> list[dict]:
    proof_need = infer_sales_proof_need(user_message, memory=memory)
    objection_type = proof_need["objection_type"]
    feature_tag = proof_need["feature_tag"]
    preferred_types = proof_need["preferred_types"] or []
    memory = memory or {}
    business_type = normalize_text(memory.get("business_type") or "").lower()
    package_key = normalize_text(memory.get("suggested_package") or "").lower()
    exclude_urls = _extract_recent_shared_urls(session_id) if session_id else []

    results: list[dict] = []
    seen_urls: set[str] = set()

    for content_type in preferred_types[:3]:
        items = find_relevant_sales_content(
            feature_tag=feature_tag,
            objection_type=objection_type,
            content_type=content_type,
            business_type=business_type,
            package_key=package_key,
            exclude_urls=exclude_urls,
            limit=limit,
        )
        for item in items:
            url = normalize_text(item.get("video_url") or item.get("url") or "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            results.append(item)
            if len(results) >= limit:
                return results

    return results


def build_trust_context_block() -> str:
    lines = [
        "Static trust/reassurance facts for eBitans:",
        "- trust issue বা online payment hesitation হলে defensive tone না নিয়ে calm reassurance দেবেন।",
    ]
    if EBITANS_ABOUT_PAGE_URL:
        lines.append(f"- Official about/trust page: {EBITANS_ABOUT_PAGE_URL}")
    if EBITANS_TRADE_LICENSE_PUBLIC_URL:
        lines.append("- Trade License certificate image is available for direct WhatsApp image share.")
    if EBITANS_DBID_CERTIFICATE_PUBLIC_URL:
        lines.append("- DBID certificate image is available for direct WhatsApp image share.")
    if EBITANS_ICT_PORTFOLIO_NOTE:
        lines.append(f"- {EBITANS_ICT_PORTFOLIO_NOTE}")
    if EBITANS_INVESTOR_NOTE:
        lines.append(f"- {EBITANS_INVESTOR_NOTE}")
    lines.append(
        "- trust-sensitive customer হলে official page + relevant proof/video/live-client link short করে share করা যাবে; একসাথে অনেক link দেওয়া যাবে না।"
    )
    lines.append(
        "- Trade License / DBID share করার সময় raw image URL text-এ paste করবেন না; এগুলো direct image হিসেবে পাঠাতে হবে।"
    )
    return "\n".join(lines)


def build_targeted_sales_proof_block(
    user_message: str,
    memory: dict | None = None,
    limit: int = 3,
    session_id: str = "",
) -> str:
    proof_need = infer_sales_proof_need(user_message, memory=memory)
    items = _collect_dynamic_proof_items(
        user_message,
        memory=memory,
        limit=limit,
        session_id=session_id,
    )

    lines: list[str] = []
    if proof_need["objection_type"] == "trust" or proof_need["feature_tag"] == "payment":
        lines.extend(_non_empty_lines([
            "Current customer concern hints at trust/payment reassurance.",
            f"About/trust page: {EBITANS_ABOUT_PAGE_URL}" if EBITANS_ABOUT_PAGE_URL else "",
            "Trade License image is available for direct WhatsApp image send." if EBITANS_TRADE_LICENSE_PUBLIC_URL else "",
            "DBID certificate image is available for direct WhatsApp image send." if EBITANS_DBID_CERTIFICATE_PUBLIC_URL else "",
            EBITANS_ICT_PORTFOLIO_NOTE,
            EBITANS_INVESTOR_NOTE,
            "Do not paste Trade License / DBID raw image URLs in the text reply.",
        ]))

    if items:
        lines.append("Relevant dynamic proof items for this customer concern:")
        for item in items:
            title = normalize_text(item.get("title") or "")
            content_type = normalize_text(item.get("content_type") or "")
            url = normalize_text(item.get("video_url") or item.get("url") or "")
            note = normalize_text(item.get("description") or "")
            if not url:
                continue
            lines.append(f"- {title}: {url} (type={content_type})")
            if note:
                lines.append(f"  use note: {note}")

    return "\n".join(lines)


def build_trust_followup_message(
    session_id: str,
    *,
    step: str = "live",
    user_message: str = "",
    memory: dict | None = None,
) -> str:
    proof_need = infer_sales_proof_need(user_message, memory=memory)
    items = _collect_dynamic_proof_items(user_message, memory=memory, limit=1, session_id=session_id)
    opener = _pick_variant(
        TRUST_FOLLOWUP_OPENERS.get(step) or TRUST_FOLLOWUP_OPENERS["live"],
        f"{session_id}:{step}:{user_message}",
    )

    lines = [opener]

    if proof_need["feature_tag"] == "payment":
        lines.append(
            "Online payment নিয়ে hesitation থাকলে আগে official info দেখে নিতে পারেন, তারপর comfortable feel করলে payment করলেও হবে।"
        )
    else:
        lines.append(
            "আপনি চাইলে আগে আমাদের official verification আর কিছু real reference দেখে নিয়ে তারপর decision নিতে পারেন।"
        )

    if EBITANS_ABOUT_PAGE_URL:
        lines.append(f"About page: {EBITANS_ABOUT_PAGE_URL}")
    requested_asset = _requested_certificate_asset(user_message)
    if requested_asset and normalize_text(requested_asset[1]):
        lines.append(f"আপনার অনুরোধ অনুযায়ী {requested_asset[0]} image হিসেবে শেয়ার করছি।")
    if EBITANS_ICT_PORTFOLIO_NOTE:
        lines.append(EBITANS_ICT_PORTFOLIO_NOTE)
    if EBITANS_INVESTOR_NOTE:
        lines.append(EBITANS_INVESTOR_NOTE)

    if items:
        item = items[0]
        title = normalize_text(item.get("title") or "Reference")
        url = normalize_text(item.get("video_url") or item.get("url") or "")
        if url:
            lines.append(f"আর এটা দেখেও idea নিতে পারেন: {title} - {url}")

    if step == "1w":
        lines.append("যদি এখনও website দিয়ে business শুরু করার plan থাকে, চাইলে আমি next stepটা short করে সাজিয়ে দিতে পারি।")
    else:
        lines.append("দেখে নিলে চাইলে আমি next step বা package sideটা short করে বুঝিয়ে দিতে পারি।")

    return "\n".join(_non_empty_lines(lines))


def _history_already_has_trust_assets(history: list[dict]) -> bool:
    recent_text = "\n".join(
        normalize_text(item.get("content") or "").lower()
        for item in (history or [])[-12:]
        if normalize_text(item.get("role") or "").lower() == "assistant"
    )
    return any(marker and marker in recent_text for marker in TRUST_MARKERS)


def maybe_send_sales_trust_reassurance_followup(
    session_id: str,
    user_message: str,
    primary_reply_text: str,
    memory: dict | None = None,
) -> dict:
    memory = memory or {}

    should_send = _has_explicit_trust_request(user_message)
    if not should_send:
        return {"sent": False, "reason": "no_explicit_trust_request"}

    if _history_already_has_trust_assets(get_sales_history_records(session_id, limit=12)):
        return {"sent": False, "reason": "trust_assets_recently_shared"}

    note = build_trust_followup_message(
        session_id,
        step="live",
        user_message=user_message,
        memory=memory,
    )
    if normalize_text(note).lower() in normalize_text(primary_reply_text).lower():
        return {"sent": False, "reason": "already_in_primary_reply"}

    results = []
    try:
        append_sales_history_message(session_id, "assistant", note)
        outbound_id = queue_outbound_message(
            session_id=session_id,
            bot_type="sales",
            source_type="auto",
            message_type="text",
            message_text=note,
            source_id=None,
            image_url="",
            scheduled_for=None,
        )
        dispatch_result = dispatch_one_outbound(outbound_id)
        results.append({
            "type": "text",
            "outbound_id": outbound_id,
            "dispatch_result": dispatch_result,
        })

        requested_asset = _requested_certificate_asset(user_message)
        image_assets = [requested_asset] if requested_asset else []
        for title, image_url in image_assets:
            if not normalize_text(image_url):
                continue
            image_caption = f"{title} reference - চাইলে আমি এই বিষয়টা short করে explain করতে পারি।"
            outbound_id = queue_outbound_message(
                session_id=session_id,
                bot_type="sales",
                source_type="auto",
                message_type="image",
                message_text=image_caption,
                source_id=None,
                image_url=image_url,
                scheduled_for=None,
            )
            dispatch_result = dispatch_one_outbound(outbound_id)
            results.append({
                "type": "image",
                "title": title,
                "outbound_id": outbound_id,
                "dispatch_result": dispatch_result,
            })

        return {"sent": True, "items": results}
    except Exception as exc:
        return {"sent": False, "reason": "error", "error": str(exc), "items": results}
