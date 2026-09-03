"""
Rotating sales-agent display names (Bangla + Roman) per WhatsApp session.
Persists assignment so one thread always sees the same persona; new sessions
advance a global counter for even distribution across Adi, Riyad, …
"""

from __future__ import annotations

from bot.db import get_connection, is_postgres
from bot.config import ECOMMERCEX_BRAND_NAME
from bot.utils import normalize_text

# Order = rotation order (sales only). One name per conversation thread.
SALES_AGENT_PERSONAS_ORDERED: tuple[dict[str, str], ...] = (
    {"key": "adi", "roman": "Adi", "bangla": "আদি"},
    {"key": "riyad", "roman": "Riyad", "bangla": "রিয়াদ"},
    {"key": "anik", "roman": "Anik", "bangla": "অনিক"},
    {"key": "raida", "roman": "Raida", "bangla": "রাইদা"},
    {"key": "tamanna", "roman": "Tamanna", "bangla": "তামান্না"},
    {"key": "tamim", "roman": "Tamim", "bangla": "তামিম"},
)

_COUNTER_KEY = "sales_agent_rotation_counter"


def persona_by_key(key: str) -> dict[str, str]:
    k = normalize_text(key or "").lower()
    for p in SALES_AGENT_PERSONAS_ORDERED:
        if p["key"] == k:
            return dict(p)
    return dict(SALES_AGENT_PERSONAS_ORDERED[0])


def _read_counter(cursor) -> int:
    cursor.execute(
        "SELECT setting_value FROM app_settings WHERE setting_key = ?",
        (_COUNTER_KEY,),
    )
    row = cursor.fetchone()
    if not row:
        return 0
    try:
        return int(normalize_text(row["setting_value"] or "0"))
    except (TypeError, ValueError):
        return 0


def _write_counter(cursor, v: int) -> None:
    cursor.execute("DELETE FROM app_settings WHERE setting_key = ?", (_COUNTER_KEY,))
    cursor.execute(
        """
        INSERT INTO app_settings (setting_key, setting_value, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        """,
        (_COUNTER_KEY, str(int(v))),
    )


def get_or_assign_sales_agent_persona(session_id: str) -> dict[str, str]:
    """
    Return the fixed persona for this session_id, allocating the next rotating
    name on first use.
    """
    sid = normalize_text(session_id or "")
    if not sid:
        return dict(SALES_AGENT_PERSONAS_ORDERED[0])

    n = len(SALES_AGENT_PERSONAS_ORDERED)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT agent_key FROM sales_session_agent WHERE session_id = ?",
            (sid,),
        )
        row = cursor.fetchone()
        row_dict = dict(row) if row else {}
        if row_dict and normalize_text(row_dict.get("agent_key") or ""):
            conn.commit()
            return persona_by_key(row_dict["agent_key"])

        v = _read_counter(cursor)
        idx = v % n
        key = SALES_AGENT_PERSONAS_ORDERED[idx]["key"]

        if is_postgres():
            # Explicit RETURNING so PostgresCursorWrapper does not append "RETURNING id"
            # (this table has no id column — only session_id PRIMARY KEY).
            cursor.execute(
                """
                INSERT INTO sales_session_agent (session_id, agent_key)
                VALUES (?, ?)
                ON CONFLICT(session_id) DO NOTHING
                RETURNING session_id
                """,
                (sid, key),
            )
            cursor.fetchone()
        else:
            cursor.execute(
                """
                INSERT OR IGNORE INTO sales_session_agent (session_id, agent_key)
                VALUES (?, ?)
                """,
                (sid, key),
            )
        rc = getattr(cursor, "rowcount", None)

        cursor.execute(
            "SELECT agent_key FROM sales_session_agent WHERE session_id = ?",
            (sid,),
        )
        row2 = cursor.fetchone()
        row2_dict = dict(row2) if row2 else {}
        assigned = normalize_text(row2_dict.get("agent_key") or key)

        if rc is not None and rc > 0:
            _write_counter(cursor, v + 1)

        conn.commit()
        return persona_by_key(assigned)


def build_sales_agent_persona_context(persona: dict[str, str]) -> str:
    """LLM-only block: fixed agent name for this thread."""
    r = persona.get("roman") or "Adi"
    b = persona.get("bangla") or "আদি"
    return (
        "Sales agent identity (শুধো sales — client-কে internal note হিসেবে দেখাবেন না):\n"
        f"- এই কথোপকথনে আপনি {ECOMMERCEX_BRAND_NAME}-এ কর্মরত Sales Executive: *{b}* ({r})।\n"
        f"- **প্রথম reply-তেই mandatory self-intro:** greeting-এর সাথেই বলুন: 'আমি {b} ({r}), {ECOMMERCEX_BRAND_NAME}-এ Sales Executive হিসেবে কর্মরত আছি।' — এটা skip বা দেরি করা যাবে না।\n"
        f"- নিজের পরিচয়ে '{ECOMMERCEX_BRAND_NAME}-এর পক্ষ থেকে' বা শুধু '{ECOMMERCEX_BRAND_NAME} থেকে' বলবেন না।\n"
        "- নিজের নাম একবার introduce হলে পরের message-এ আর repeat করবেন না।\n"
        "- এই থ্রেডে অন্য নাম বা অন্য persona ব্যবহার করবেন না।"
    )


def build_sales_agent_self_intro(persona: dict[str, str] | None) -> str:
    if not persona:
        return ""
    roman = normalize_text(persona.get("roman") or "")
    bangla = normalize_text(persona.get("bangla") or "")
    if not bangla:
        return ""
    name = f"{bangla} ({roman})" if roman else bangla
    return f"আমি {name}, {ECOMMERCEX_BRAND_NAME}-এ Sales Executive হিসেবে কর্মরত আছি।"
