from __future__ import annotations

from bot.db import get_connection
from bot.lead_memory_manager import get_active_lead_memory
from bot.sales.conversion import detect_sales_intent
from bot.utils import normalize_text, truncate_text

ALLOWED_VERDICTS = {"like", "dislike"}
ALLOWED_USE_MODES = {"exact", "guidance"}
ALLOWED_APPROVAL_STATUSES = {
    "pending",
    "approved_guidance",
    "approved_template",
    "approved_exact",
    "denied",
}
MAX_CONTEXT_SCAN = 250

TOPIC_PATTERNS = {
    "payment_gateway_feature": [
        "payment gateway", "gateway", "ssl", "sslcommerz", "online payment",
        "পেমেন্ট গেটওয়ে", "পেমেন্ট গেটওয়ে", "অনলাইন পেমেন্ট",
    ],
    "payment_process": [
        "payment korbo", "payment kivabe", "bkash", "nagad", "merchant number",
        "কিভাবে পেমেন্ট", "পেমেন্ট করবো", "বিকাশ", "নগদ",
    ],
    "theme_preview": [
        "theme", "থিম", "look", "লুক", "design dekhte", "থিম দেখতে",
    ],
    "demo_request": [
        "demo", "ডেমো", "sample", "preview", "reference",
    ],
    "logo_creation_service": [
        "logo তৈরি", "logo বান", "logo create", "logo design", "লোগো বান", "লোগো তৈরি",
    ],
    "logo_upload_feature": [
        "logo bos", "logo upload", "logo add", "লোগো বস", "লোগো আপলোড", "লোগো add",
    ],
    "package_price": [
        "package price", "প্যাকেজের প্রাইস", "package er price", "monthly", "yearly", "দাম", "প্রাইস",
    ],
    "live_client_proof": [
        "live client", "real client", "client website", "ক্লায়েন্ট website", "লাইভ ক্লায়েন্ট",
    ],
}

# Confidence thresholds for frequency-weighted feedback (#12)
_CONFIDENCE_LOW = 1       # single occurrence — note it, but don't enforce
_CONFIDENCE_MED = 4       # 2-4 occurrences — apply with medium weight
_CONFIDENCE_HIGH = 5      # 5+ occurrences — enforce strongly


def _confidence_label(count: int) -> str:
    if count >= _CONFIDENCE_HIGH:
        return "ENFORCE"
    if count >= _CONFIDENCE_LOW + 1:
        return "PREFER"
    return "NOTE"


def _count_pattern_occurrences(rows: list, verdict: str) -> dict:
    """Return {dedupe_key: count} for all patterns of a given verdict."""
    counts: dict = {}
    for row in rows:
        if row.get("verdict") != verdict:
            continue
        key = normalize_text(
            row.get("preferred_reply") or row.get("reply_excerpt") or ""
        ).lower()
        if key:
            counts[key] = counts.get(key, 0) + 1
    return counts


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value or default)
    except Exception:
        return default


def _infer_topic_key(text: str) -> str:
    lowered = normalize_text(text).lower()
    if not lowered:
        return ""
    for topic_key, markers in TOPIC_PATTERNS.items():
        if any(marker in lowered for marker in markers):
            return topic_key
    return ""


def _infer_corrected_intent_key(text: str) -> str:
    lowered = normalize_text(text).lower()
    if not lowered:
        return ""
    intent_info = detect_sales_intent(lowered, "")
    primary = normalize_text(intent_info.get("primary_intent") or "")
    topic = _infer_topic_key(lowered)
    if topic == "payment_gateway_feature":
        return "feature"
    if topic == "payment_process":
        return "payment"
    if topic in {"theme_preview", "demo_request", "live_client_proof"}:
        return "demo"
    if topic in {"logo_creation_service", "logo_upload_feature"}:
        return "addon_inquiry"
    return primary


def _extract_misunderstanding_note(note: str, preferred_reply: str) -> str:
    combined = normalize_text(f"{note}\n{preferred_reply}")
    if not combined:
        return ""
    if any(
        marker in combined.lower()
        for marker in [
            "ashole", "actually", "uni", "ustomer", "customer", "jante chaise",
            "jante cheyeche", "bot", "ভুল", "চাইছে", "জানতে চেয়েছে", "জানতে চাইছে",
        ]
    ):
        return truncate_text(combined, 500)
    return ""


def _normalize_use_mode(value: str) -> str:
    normalized = normalize_text(value).lower()
    return normalized if normalized in ALLOWED_USE_MODES else "guidance"


def _normalize_approval_status(value: str) -> str:
    normalized = normalize_text(value).lower()
    return normalized if normalized in ALLOWED_APPROVAL_STATUSES else "pending"


def _is_feedback_learning_allowed(row: dict) -> bool:
    approval_status = _normalize_approval_status(row.get("approval_status") or "")
    return approval_status in {"approved_guidance", "approved_template", "approved_exact"}


def _looks_like_meta_correction_text(text: str) -> bool:
    lowered = normalize_text(text).lower()
    if not lowered:
        return False
    return any(
        marker in lowered
        for marker in [
            "ashole", "actually", "uni", "customer", "bot", "jante chaise",
            "jante cheyeche", "জানতে চেয়েছে", "জানতে চাইছে", "ভুল বুঝছে", "ভুল বুঝেছে",
            "eta na", "এটা না", "reply dise", "উনি", "shey",
        ]
    )


def _load_assistant_message(cursor, message_id: int):
    cursor.execute(
        """
        SELECT id, bot_type, session_id, content, prompt_variant
        FROM messages
        WHERE id = ? AND role = 'assistant'
        """,
        (message_id,),
    )
    return cursor.fetchone()


def _load_previous_user_message(cursor, message_id: int, session_id: str, bot_type: str):
    cursor.execute(
        """
        SELECT id, content
        FROM messages
        WHERE session_id = ?
          AND bot_type = ?
          AND role = 'user'
          AND id < ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (session_id, bot_type, message_id),
    )
    return cursor.fetchone()


def _derive_feedback_context(
    bot_type: str,
    session_id: str,
    user_excerpt: str,
    reply_excerpt: str,
) -> dict:
    memory = get_active_lead_memory(session_id, bot_type) or {}
    stage = normalize_text(memory.get("sales_stage") or "")
    lead_score = _safe_int(memory.get("lead_score"))
    next_action = normalize_text(memory.get("next_best_action") or "")
    intent_key = ""
    objection_type = normalize_text(memory.get("last_objection") or "")

    if bot_type == "sales":
        intent_info = detect_sales_intent(user_excerpt, reply_excerpt)
        intent_key = normalize_text(intent_info.get("primary_intent") or "")
        objection_type = normalize_text(
            intent_info.get("objection") or objection_type or ""
        )

    return {
        "user_excerpt": truncate_text(normalize_text(user_excerpt), 500),
        "intent_key": truncate_text(intent_key, 80),
        "objection_type": truncate_text(objection_type, 80),
        "sales_stage": truncate_text(stage, 80),
        "lead_score": lead_score,
        "next_best_action": truncate_text(next_action, 120),
        "current_topic_key": truncate_text(_infer_topic_key(user_excerpt), 80),
    }


def _serialize_feedback_row(row) -> dict:
    return {
        "id": row["id"],
        "message_id": row["message_id"],
        "session_id": row["session_id"],
        "bot_type": row["bot_type"],
        "prompt_variant": row["prompt_variant"] or "",
        "verdict": row["verdict"] or "",
        "note": row["note"] or "",
        "preferred_reply": row["preferred_reply"] or "",
        "reply_excerpt": row["reply_excerpt"] or "",
        "user_excerpt": row["user_excerpt"] or "",
        "intent_key": row["intent_key"] or "",
        "objection_type": row["objection_type"] or "",
        "sales_stage": row["sales_stage"] or "",
        "lead_score": _safe_int(row["lead_score"]),
        "next_best_action": row["next_best_action"] or "",
        "original_topic_key": row["original_topic_key"] or "",
        "wrong_intent_key": row["wrong_intent_key"] or "",
        "wrong_topic_key": row["wrong_topic_key"] or "",
        "corrected_intent_key": row["corrected_intent_key"] or "",
        "corrected_topic_key": row["corrected_topic_key"] or "",
        "misunderstanding_note": row["misunderstanding_note"] or "",
        "feedback_use_mode": _normalize_use_mode(row["feedback_use_mode"] or ""),
        "approval_status": _normalize_approval_status(row["approval_status"] or ""),
        "approval_note": row["approval_note"] or "",
        "approved_by": row["approved_by"] or "",
        "approved_at": row["approved_at"],
        "created_at": row["created_at"],
    }


def save_reply_feedback(
    message_id: int,
    verdict: str,
    note: str = "",
    preferred_reply: str = "",
    wrong_intent_key: str = "",
    corrected_intent_key: str = "",
    wrong_topic_key: str = "",
    corrected_topic_key: str = "",
    feedback_use_mode: str = "",
):
    normalized_verdict = normalize_text(verdict).lower()
    if normalized_verdict not in ALLOWED_VERDICTS:
        return {"success": False, "error": "verdict must be like or dislike"}, 400

    with get_connection() as conn:
        cursor = conn.cursor()
        row = _load_assistant_message(cursor, message_id)
        if not row:
            return {"success": False, "error": "Assistant message not found"}, 404

        user_row = _load_previous_user_message(
            cursor,
            message_id,
            row["session_id"],
            row["bot_type"],
        )
        feedback_context = _derive_feedback_context(
            row["bot_type"],
            row["session_id"],
            user_row["content"] if user_row else "",
            row["content"] or "",
        )
        inferred_wrong_intent = truncate_text(
            feedback_context.get("intent_key") or "",
            80,
        )
        inferred_wrong_topic = truncate_text(
            _infer_topic_key(row["content"] or "") or feedback_context.get("current_topic_key") or "",
            80,
        )
        normalized_wrong_intent_key = truncate_text(
            normalize_text(wrong_intent_key).lower() or inferred_wrong_intent,
            80,
        )
        normalized_wrong_topic_key = truncate_text(
            normalize_text(wrong_topic_key).lower() or inferred_wrong_topic,
            80,
        )
        normalized_corrected_intent_key = truncate_text(
            normalize_text(corrected_intent_key).lower()
            or _infer_corrected_intent_key(f"{note}\n{preferred_reply}")
            or feedback_context.get("intent_key")
            or "",
            80,
        )
        normalized_corrected_topic_key = truncate_text(
            normalize_text(corrected_topic_key).lower()
            or _infer_topic_key(f"{note}\n{preferred_reply}")
            or feedback_context.get("current_topic_key")
            or "",
            80,
        )
        normalized_use_mode = _normalize_use_mode(feedback_use_mode)
        misunderstanding_note = _extract_misunderstanding_note(note, preferred_reply)
        normalized_preferred_reply = truncate_text(normalize_text(preferred_reply), 1200)
        if _looks_like_meta_correction_text(normalized_preferred_reply):
            if not misunderstanding_note:
                misunderstanding_note = truncate_text(normalized_preferred_reply, 500)
            normalized_preferred_reply = ""
            if not feedback_use_mode:
                normalized_use_mode = "guidance"

        cursor.execute(
            """
            DELETE FROM reply_feedback
            WHERE message_id = ?
            """,
            (message_id,),
        )

        cursor.execute(
            """
            INSERT INTO reply_feedback (
                message_id,
                session_id,
                bot_type,
                prompt_variant,
                verdict,
                note,
                preferred_reply,
                reply_excerpt,
                user_excerpt,
                intent_key,
                objection_type,
                sales_stage,
                lead_score,
                next_best_action,
                original_topic_key,
                wrong_intent_key,
                wrong_topic_key,
                corrected_intent_key,
                corrected_topic_key,
                misunderstanding_note,
                feedback_use_mode,
                approval_status,
                approval_note,
                approved_by,
                approved_at,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                message_id,
                row["session_id"],
                row["bot_type"],
                row["prompt_variant"] or "",
                normalized_verdict,
                truncate_text(normalize_text(note), 500),
                normalized_preferred_reply,
                truncate_text(normalize_text(row["content"] or ""), 500),
                feedback_context["user_excerpt"],
                feedback_context["intent_key"],
                feedback_context["objection_type"],
                feedback_context["sales_stage"],
                feedback_context["lead_score"],
                feedback_context["next_best_action"],
                inferred_wrong_topic,
                normalized_wrong_intent_key,
                normalized_wrong_topic_key,
                normalized_corrected_intent_key,
                normalized_corrected_topic_key,
                misunderstanding_note,
                normalized_use_mode,
                "pending",
                "",
                "",
                None,
            ),
        )
        feedback_id = cursor.lastrowid
        conn.commit()

    return {
        "success": True,
        "feedback": {
            "id": feedback_id,
            "message_id": message_id,
            "session_id": row["session_id"],
            "bot_type": row["bot_type"],
            "prompt_variant": row["prompt_variant"] or "",
            "verdict": normalized_verdict,
            "note": truncate_text(normalize_text(note), 500),
            "preferred_reply": normalized_preferred_reply,
            "reply_excerpt": truncate_text(normalize_text(row["content"] or ""), 500),
            **feedback_context,
            "original_topic_key": inferred_wrong_topic,
            "wrong_intent_key": normalized_wrong_intent_key,
            "wrong_topic_key": normalized_wrong_topic_key,
            "corrected_intent_key": normalized_corrected_intent_key,
            "corrected_topic_key": normalized_corrected_topic_key,
            "misunderstanding_note": misunderstanding_note,
            "feedback_use_mode": normalized_use_mode,
            "approval_status": "pending",
            "approval_note": "",
            "approved_by": "",
            "approved_at": None,
        },
    }, 200


def get_reply_feedback_for_session(session_id: str, bot_type: str = ""):
    with get_connection() as conn:
        cursor = conn.cursor()
        if normalize_text(bot_type):
            cursor.execute(
                """
                SELECT *
                FROM reply_feedback
                WHERE session_id = ? AND bot_type = ?
                ORDER BY id DESC
                """,
                (session_id, bot_type),
            )
        else:
            cursor.execute(
                """
                SELECT *
                FROM reply_feedback
                WHERE session_id = ?
                ORDER BY id DESC
                """,
                (session_id,),
            )
        rows = cursor.fetchall()

    return [_serialize_feedback_row(row) for row in rows]


def list_reply_feedback_items(
    bot_type: str = "",
    verdict: str = "",
    intent_key: str = "",
    has_preferred_reply: str = "",
    approval_status: str = "",
    limit: int = 30,
):
    filters = []
    params: list[object] = []

    normalized_bot_type = normalize_text(bot_type)
    normalized_verdict = normalize_text(verdict).lower()
    normalized_intent = normalize_text(intent_key).lower()
    normalized_preferred = normalize_text(has_preferred_reply).lower()
    normalized_approval_status = _normalize_approval_status(approval_status) if normalize_text(approval_status) else ""

    if normalized_bot_type:
        filters.append("bot_type = ?")
        params.append(normalized_bot_type)
    if normalized_verdict in ALLOWED_VERDICTS:
        filters.append("verdict = ?")
        params.append(normalized_verdict)
    if normalized_intent:
        filters.append("intent_key = ?")
        params.append(normalized_intent)
    if normalized_preferred in {"1", "true", "yes"}:
        filters.append("COALESCE(preferred_reply, '') <> ''")
    if normalized_approval_status:
        filters.append("approval_status = ?")
        params.append(normalized_approval_status)

    query = "SELECT * FROM reply_feedback"
    if filters:
        query += " WHERE " + " AND ".join(filters)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(_safe_int(limit, 30), 100)))

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

    return [_serialize_feedback_row(row) for row in rows]


def update_reply_feedback_approval(
    feedback_id: int,
    approval_status: str,
    approved_by: str = "",
    approval_note: str = "",
):
    normalized_status = _normalize_approval_status(approval_status)
    if normalized_status not in ALLOWED_APPROVAL_STATUSES:
        return {"success": False, "error": "invalid approval_status"}, 400

    normalized_approved_by = truncate_text(normalize_text(approved_by), 120)
    normalized_note = truncate_text(normalize_text(approval_note), 500)

    # Keep use mode aligned with the approval decision.
    use_mode_sql = (
        "CASE "
        "WHEN ? = 'approved_exact' THEN 'exact' "
        "WHEN ? IN ('approved_guidance', 'approved_template') THEN "
        "CASE WHEN COALESCE(feedback_use_mode, '') = 'exact' AND ? <> 'approved_exact' THEN 'guidance' "
        "ELSE COALESCE(NULLIF(feedback_use_mode, ''), 'guidance') END "
        "ELSE feedback_use_mode "
        "END"
    )

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM reply_feedback WHERE id = ?",
            (feedback_id,),
        )
        row = cursor.fetchone()
        if not row:
            return {"success": False, "error": "feedback not found"}, 404

        cursor.execute(
            f"""
            UPDATE reply_feedback
            SET approval_status = ?,
                approval_note = ?,
                approved_by = ?,
                approved_at = CURRENT_TIMESTAMP,
                feedback_use_mode = {use_mode_sql}
            WHERE id = ?
            """,
            (
                normalized_status,
                normalized_note,
                normalized_approved_by,
                normalized_status,
                normalized_status,
                normalized_status,
                feedback_id,
            ),
        )
        conn.commit()

        cursor.execute("SELECT * FROM reply_feedback WHERE id = ?", (feedback_id,))
        updated = cursor.fetchone()

    return {"success": True, "feedback": _serialize_feedback_row(updated)}, 200


def _build_current_feedback_context(
    bot_type: str,
    session_id: str = "",
    user_message: str = "",
    memory: dict | None = None,
) -> dict:
    memory = memory or {}
    current_stage = normalize_text(memory.get("sales_stage") or "")
    current_intent = ""
    current_objection = normalize_text(memory.get("last_objection") or "")

    if bot_type == "sales":
        live_memory = get_active_lead_memory(session_id, bot_type) if session_id else {}
        if live_memory and not memory:
            memory = live_memory
            current_stage = normalize_text(memory.get("sales_stage") or "")
            current_objection = normalize_text(memory.get("last_objection") or "")
        intent_info = detect_sales_intent(user_message, "")
        current_intent = normalize_text(intent_info.get("primary_intent") or "")
        current_objection = normalize_text(
            intent_info.get("objection") or current_objection or ""
        )

    return {
        "intent_key": current_intent,
        "objection_type": current_objection,
        "sales_stage": current_stage,
        "topic_key": truncate_text(_infer_topic_key(user_message), 80),
    }


def _feedback_match_score(row: dict, current: dict) -> int:
    score = 0
    row_intent = row.get("corrected_intent_key") or row.get("intent_key")
    if current.get("intent_key") and row_intent == current["intent_key"]:
        score += 8
    wrong_intent = row.get("wrong_intent_key") or ""
    if current.get("intent_key") and wrong_intent == current["intent_key"]:
        score += 3
    if current.get("objection_type") and row.get("objection_type") == current["objection_type"]:
        score += 7
    if current.get("sales_stage") and row.get("sales_stage") == current["sales_stage"]:
        score += 4
    row_topic = row.get("corrected_topic_key") or row.get("wrong_topic_key") or row.get("original_topic_key")
    if current.get("topic_key") and row_topic == current["topic_key"]:
        score += 9
    wrong_topic = row.get("wrong_topic_key") or row.get("original_topic_key")
    if current.get("topic_key") and wrong_topic == current["topic_key"]:
        score += 3
    if row.get("preferred_reply"):
        score += 1
    if row.get("feedback_use_mode") == "exact":
        score += 2
    return score


def _pick_feedback_examples(rows: list[dict], verdict: str, limit: int, current: dict):
    counts = _count_pattern_occurrences(rows, verdict)
    ranked = []
    for row in rows:
        if not _is_feedback_learning_allowed(row):
            continue
        if row.get("verdict") != verdict:
            continue
        if not normalize_text(row.get("reply_excerpt") or ""):
            continue
        base_score = _feedback_match_score(row, current)
        key = normalize_text(
            row.get("preferred_reply") or row.get("reply_excerpt") or ""
        ).lower()
        freq = counts.get(key, 1)
        # Boost score by frequency: +5 per occurrence beyond first, capped at +20
        freq_boost = min((freq - 1) * 5, 20)
        ranked.append((base_score + freq_boost, freq, row))

    ranked.sort(key=lambda item: (item[0], item[2]["id"]), reverse=True)

    selected = []
    seen = set()
    for score, freq, row in ranked:
        dedupe_key = normalize_text(
            row.get("preferred_reply") or row.get("reply_excerpt") or ""
        ).lower()
        if not dedupe_key or dedupe_key in seen:
            continue
        selected.append((score, freq, row))
        seen.add(dedupe_key)
        if len(selected) >= limit:
            break
    return selected


def build_reply_feedback_context_block(
    bot_type: str,
    session_id: str = "",
    user_message: str = "",
    memory: dict | None = None,
    limit_per_verdict: int = 2,
) -> str:
    current = _build_current_feedback_context(
        bot_type,
        session_id=session_id,
        user_message=user_message,
        memory=memory or {},
    )

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT *
            FROM reply_feedback
            WHERE bot_type = ?
              AND approval_status IN ('approved_guidance', 'approved_template', 'approved_exact')
            ORDER BY id DESC
            LIMIT ?
            """,
            (bot_type, MAX_CONTEXT_SCAN),
        )
        rows = [_serialize_feedback_row(row) for row in cursor.fetchall()]

    liked = _pick_feedback_examples(rows, "like", limit_per_verdict, current)
    disliked = _pick_feedback_examples(rows, "dislike", limit_per_verdict, current)

    if not liked and not disliked:
        return ""

    parts = []
    if liked:
        lines = ["Operator-approved reply patterns (frequency-weighted — ENFORCE means confirmed 5+ times):"]
        for score, freq, item in liked:
            preferred_reply = item["preferred_reply"] or item["reply_excerpt"]
            confidence = _confidence_label(freq)
            use_mode = _normalize_use_mode(item.get("feedback_use_mode") or "")
            line = f"- [{confidence}] {'Use exactly' if use_mode == 'exact' else 'Prefer'}: {preferred_reply}"
            meta = []
            if item["corrected_intent_key"] or item["intent_key"]:
                meta.append(f"intent={item['corrected_intent_key'] or item['intent_key']}")
            if item.get("wrong_intent_key"):
                meta.append(f"wrong_intent={item['wrong_intent_key']}")
            if item["objection_type"]:
                meta.append(f"objection={item['objection_type']}")
            if item["sales_stage"]:
                meta.append(f"stage={item['sales_stage']}")
            if item["corrected_topic_key"] or item.get("wrong_topic_key") or item["original_topic_key"]:
                meta.append(f"topic={item['corrected_topic_key'] or item.get('wrong_topic_key') or item['original_topic_key']}")
            if item.get("wrong_topic_key"):
                meta.append(f"wrong_topic={item['wrong_topic_key']}")
            if freq > 1:
                meta.append(f"confirmed={freq}x")
            if meta:
                line += f" | Context: {', '.join(meta)}"
            if item.get("misunderstanding_note"):
                line += f" | Note: {item['misunderstanding_note']}"
            lines.append(line)
        parts.append("\n".join(lines))

    if disliked:
        lines = ["Avoid these reply styles (ENFORCE means operator flagged 5+ times — never use):"]
        for score, freq, item in disliked:
            confidence = _confidence_label(freq)
            line = f"- [{confidence}] Avoid: {item['reply_excerpt']}"
            if item["preferred_reply"]:
                use_mode = _normalize_use_mode(item.get("feedback_use_mode") or "")
                line += f" | {'Use instead' if use_mode == 'exact' else 'Better direction'}: {item['preferred_reply']}"
            meta = []
            if item["corrected_intent_key"] or item["intent_key"]:
                meta.append(f"intent={item['corrected_intent_key'] or item['intent_key']}")
            if item.get("wrong_intent_key"):
                meta.append(f"wrong_intent={item['wrong_intent_key']}")
            if item["objection_type"]:
                meta.append(f"objection={item['objection_type']}")
            if item["sales_stage"]:
                meta.append(f"stage={item['sales_stage']}")
            if item["corrected_topic_key"] or item.get("wrong_topic_key") or item["original_topic_key"]:
                meta.append(f"topic={item['corrected_topic_key'] or item.get('wrong_topic_key') or item['original_topic_key']}")
            if item.get("wrong_topic_key"):
                meta.append(f"wrong_topic={item['wrong_topic_key']}")
            if freq > 1:
                meta.append(f"flagged={freq}x")
            if meta:
                line += f" | Context: {', '.join(meta)}"
            if item.get("misunderstanding_note"):
                line += f" | Misunderstanding: {item['misunderstanding_note']}"
            lines.append(line)
        parts.append("\n".join(lines))

    confusion_examples = []
    seen_confusions = set()
    for row in rows:
        if not _is_feedback_learning_allowed(row):
            continue
        wrong_topic = normalize_text(row.get("wrong_topic_key") or row.get("original_topic_key") or "")
        wrong_intent = normalize_text(row.get("wrong_intent_key") or row.get("intent_key") or "")
        corrected_topic = normalize_text(row.get("corrected_topic_key") or "")
        corrected_intent = normalize_text(row.get("corrected_intent_key") or "")
        misunderstanding_note = normalize_text(row.get("misunderstanding_note") or "")
        if not (corrected_topic or corrected_intent or misunderstanding_note):
            continue
        dedupe = f"{wrong_topic}|{wrong_intent}|{corrected_topic}|{corrected_intent}|{misunderstanding_note[:80]}"
        if dedupe in seen_confusions:
            continue
        if current.get("topic_key") and corrected_topic and corrected_topic != current.get("topic_key") and wrong_topic != current.get("topic_key"):
            continue
        confusion_examples.append(row)
        seen_confusions.add(dedupe)
        if len(confusion_examples) >= 2:
            break

    if confusion_examples:
        lines = ["Customer-understanding corrections from operators:"]
        for item in confusion_examples:
            wrong_topic = normalize_text(item.get("wrong_topic_key") or item.get("original_topic_key") or "")
            wrong_intent = normalize_text(item.get("wrong_intent_key") or item.get("intent_key") or "")
            corrected_topic = normalize_text(item.get("corrected_topic_key") or "")
            corrected_intent = normalize_text(item.get("corrected_intent_key") or "")
            misunderstanding_note = normalize_text(item.get("misunderstanding_note") or "")
            line = "- Similar wording এ guess করবেন না."
            meta = []
            if wrong_intent:
                meta.append(f"avoid_intent={wrong_intent}")
            if wrong_topic:
                meta.append(f"avoid_topic={wrong_topic}")
            if corrected_topic:
                meta.append(f"understand_topic={corrected_topic}")
            if corrected_intent:
                meta.append(f"intent={corrected_intent}")
            if meta:
                line += " " + ", ".join(meta)
            if misunderstanding_note:
                line += f" | Operator note: {misunderstanding_note}"
            lines.append(line)
        parts.append("\n".join(lines))

    return "\n\n".join(parts).strip()


def get_reply_feedback_summary(bot_type: str = "sales"):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                COALESCE(prompt_variant, '') AS prompt_variant,
                verdict,
                COUNT(*) AS total
            FROM reply_feedback
            WHERE bot_type = ?
            GROUP BY COALESCE(prompt_variant, ''), verdict
            ORDER BY prompt_variant ASC, verdict ASC
            """,
            (bot_type,),
        )
        rows = cursor.fetchall()

    summary = {}
    for row in rows:
        variant = normalize_text(row["prompt_variant"] or "") or "unknown"
        verdict = normalize_text(row["verdict"] or "")
        bucket = summary.setdefault(variant, {"like": 0, "dislike": 0, "total": 0})
        bucket[verdict] = int(row["total"] or 0)
        bucket["total"] = bucket.get("like", 0) + bucket.get("dislike", 0)

    return summary


def build_pattern_blacklist_hint(bot_type: str = "sales", min_count: int = 1, limit: int = 8) -> str:
    """
    #13 — Pattern blacklist enforcement.
    Returns a hint block listing disliked reply patterns to actively avoid.
    min_count=1 includes all; min_count=5 only enforced patterns.
    Never shown to customer — injected into system prompt only.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                reply_excerpt,
                COALESCE(preferred_reply, '') AS preferred_reply,
                COALESCE(intent_key, '') AS intent_key,
                COALESCE(objection_type, '') AS objection_type,
                COUNT(*) AS freq
            FROM reply_feedback
            WHERE bot_type = ?
              AND verdict = 'dislike'
              AND approval_status IN ('approved_guidance', 'approved_template', 'approved_exact')
              AND COALESCE(reply_excerpt, '') <> ''
            GROUP BY
                reply_excerpt,
                COALESCE(preferred_reply, ''),
                COALESCE(intent_key, ''),
                COALESCE(objection_type, '')
            HAVING COUNT(*) >= ?
            ORDER BY COUNT(*) DESC, reply_excerpt ASC
            LIMIT ?
            """,
            (bot_type, min_count, limit),
        )
        rows = cursor.fetchall()

    if not rows:
        return ""

    lines = ["BLACKLISTED REPLY PATTERNS — never reproduce these:"]
    for row in rows:
        freq = int(row["freq"] or 1)
        confidence = _confidence_label(freq)
        line = f"- [{confidence}] NEVER: {row['reply_excerpt']}"
        if row["preferred_reply"]:
            line += f" → Instead say: {row['preferred_reply']}"
        meta = []
        if row["intent_key"]:
            meta.append(f"intent={row['intent_key']}")
        if row["objection_type"]:
            meta.append(f"objection={row['objection_type']}")
        if meta:
            line += f" ({', '.join(meta)})"
        lines.append(line)

    return "\n".join(lines)


def get_reply_feedback_learning_overview(bot_type: str = "sales"):
    items = list_reply_feedback_items(bot_type=bot_type, limit=100)
    summary = {
        "total_feedback": len(items),
        "likes": 0,
        "dislikes": 0,
        "corrected_replies": 0,
        "learning_ready": 0,
        "pending_approval": 0,
        "approved": 0,
        "denied": 0,
    }
    by_intent: dict[str, dict] = {}
    by_objection: dict[str, dict] = {}

    for item in items:
        verdict = normalize_text(item.get("verdict") or "").lower()
        approval_status = _normalize_approval_status(item.get("approval_status") or "")
        has_structured_correction = bool(
            normalize_text(item.get("preferred_reply") or "")
            or normalize_text(item.get("corrected_intent_key") or "")
            or normalize_text(item.get("corrected_topic_key") or "")
            or normalize_text(item.get("misunderstanding_note") or "")
        )
        if verdict == "like":
            summary["likes"] += 1
        elif verdict == "dislike":
            summary["dislikes"] += 1

        if has_structured_correction:
            summary["corrected_replies"] += 1
            if verdict == "dislike" and _is_feedback_learning_allowed(item):
                summary["learning_ready"] += 1

        if approval_status == "pending":
            summary["pending_approval"] += 1
        elif approval_status == "denied":
            summary["denied"] += 1
        elif approval_status.startswith("approved_"):
            summary["approved"] += 1

        intent = normalize_text(item.get("intent_key") or "") or "general"
        intent_bucket = by_intent.setdefault(
            intent,
            {"intent_key": intent, "like": 0, "dislike": 0, "total": 0, "corrected": 0},
        )
        intent_bucket[verdict] = intent_bucket.get(verdict, 0) + 1
        intent_bucket["total"] += 1
        if has_structured_correction:
            intent_bucket["corrected"] += 1

        objection = normalize_text(item.get("objection_type") or "") or "none"
        objection_bucket = by_objection.setdefault(
            objection,
            {
                "objection_type": objection,
                "like": 0,
                "dislike": 0,
                "total": 0,
                "corrected": 0,
            },
        )
        objection_bucket[verdict] = objection_bucket.get(verdict, 0) + 1
        objection_bucket["total"] += 1
        if has_structured_correction:
            objection_bucket["corrected"] += 1

    intents = sorted(by_intent.values(), key=lambda item: (-item["total"], item["intent_key"]))
    objections = sorted(
        by_objection.values(),
        key=lambda item: (-item["total"], item["objection_type"]),
    )

    return {
        "summary": summary,
        "intents": intents[:8],
        "objections": objections[:8],
        "prompt_variants": get_reply_feedback_summary(bot_type),
    }
