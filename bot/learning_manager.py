from bot.db import get_connection
from bot.utils import normalize_text


UNCERTAINTY_PATTERNS = [
    "আমি নিশ্চিত না",
    "আমি এই মুহূর্তে",
    "আমি check করে জানাচ্ছি",
    "একটু সময় দিবেন",
    "একটু সময় দিবেন",
    "উত্তর দিতে পারছি না",
    "ans dite parchi na",
    "placeholder",
    "জানি না",
    "not sure",
    "could not process",
]


def detect_learning_gap_reason(user_message: str, bot_reply: str, reply_source: str) -> str:
    reply_source = normalize_text(reply_source).lower()
    user_message = normalize_text(user_message)
    bot_reply = normalize_text(bot_reply)

    if reply_source == "fallback":
        return "fallback_reply_used"

    if "explicit_unknown_reply" in reply_source or reply_source.endswith(":unknown"):
        return "explicit_unknown_reply"

    if not bot_reply:
        return "empty_reply"

    lowered_reply = bot_reply.lower()
    for pattern in UNCERTAINTY_PATTERNS:
        if pattern.lower() in lowered_reply:
            return "uncertain_reply"

    question_signals = ["?", "কিভাবে", "কেন", "কোথায়", "কত", "কি", "how", "why", "where", "what"]
    if any(signal in user_message.lower() for signal in [s.lower() for s in question_signals]) and len(bot_reply) < 25:
        return "weak_answer"

    return ""


def log_learning_question(
    session_id: str,
    bot_type: str,
    user_message: str,
    bot_reply: str,
    reply_source: str,
    gap_reason: str,
):
    session_id = normalize_text(session_id)
    bot_type = normalize_text(bot_type)
    user_message = normalize_text(user_message)
    bot_reply = normalize_text(bot_reply)
    reply_source = normalize_text(reply_source)
    gap_reason = normalize_text(gap_reason)

    if not session_id or not bot_type or not user_message or not gap_reason:
        return None

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id
            FROM learning_questions
            WHERE session_id = ?
              AND bot_type = ?
              AND user_message = ?
              AND status = 'open'
            ORDER BY id DESC
            LIMIT 1
        """, (session_id, bot_type, user_message))

        existing = cursor.fetchone()
        if existing:
            return existing["id"]

        cursor.execute("""
            INSERT INTO learning_questions (
                session_id,
                bot_type,
                user_message,
                bot_reply,
                reply_source,
                gap_reason,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, 'open')
        """, (
            session_id,
            bot_type,
            user_message,
            bot_reply,
            reply_source,
            gap_reason,
        ))

        conn.commit()
        return cursor.lastrowid


def get_learning_questions(status: str = None, bot_type: str = None):
    query = """
        SELECT
            id,
            session_id,
            bot_type,
            user_message,
            bot_reply,
            reply_source,
            status,
            gap_reason,
            manual_answer,
            training_content,
            created_at,
            updated_at,
            resolved_at
        FROM learning_questions
        WHERE 1=1
    """
    params = []

    if status:
        query += " AND status = ?"
        params.append(normalize_text(status))

    if bot_type:
        query += " AND bot_type = ?"
        params.append(normalize_text(bot_type))

    query += " ORDER BY id DESC"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def get_learning_question_by_id(question_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                user_message,
                bot_reply,
                reply_source,
                status,
                gap_reason,
                manual_answer,
                training_content,
                created_at,
                updated_at,
                resolved_at
            FROM learning_questions
            WHERE id = ?
        """, (question_id,))
        row = cursor.fetchone()

    return dict(row) if row else None


def resolve_learning_question(
    question_id: int,
    manual_answer: str,
    training_content: str = "",
):
    manual_answer = normalize_text(manual_answer)
    training_content = normalize_text(training_content)

    if not manual_answer:
        raise ValueError("manual_answer is required")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE learning_questions
            SET status = 'resolved',
                manual_answer = ?,
                training_content = ?,
                updated_at = CURRENT_TIMESTAMP,
                resolved_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (manual_answer, training_content or None, question_id))
        conn.commit()
        return cursor.rowcount > 0
