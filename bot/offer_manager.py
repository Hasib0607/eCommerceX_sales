from bot.db import get_connection
from bot.utils import normalize_text


PACKAGE_OFFER_RANGES = {
    "basic": (10, 25),
    "standard": (15, 30),
    "standard plus": (20, 35),
    "premium": (25, 40),
}

FOLLOWUP_OFFER_RANGE = (30, 60)

PACKAGE_LABELS = {
    "basic": "Basic",
    "standard": "Standard",
    "standard plus": "Standard Plus",
    "premium": "Premium",
}

PACKAGE_YEARLY_PRICES = {
    "basic": 10188,
    "standard": 17880,
    "standard plus": 30000,
    "premium": 47880,
}


def normalize_package_key(value: str) -> str:
    text = normalize_text(value or "").lower().replace("_", " ").replace("-", " ")
    text = " ".join(text.split())
    if "standard plus" in text or "standard+" in text:
        return "standard plus"
    if "premium" in text or "প্রিম" in text:
        return "premium"
    if "standard" in text or "স্ট্যান্ডার্ড" in text:
        return "standard"
    if "basic" in text or "বেসিক" in text:
        return "basic"
    return ""


def package_label(package_key: str) -> str:
    key = normalize_package_key(package_key)
    return PACKAGE_LABELS.get(key, "Yearly")


def package_yearly_price(package_key: str) -> int:
    key = normalize_package_key(package_key)
    return int(PACKAGE_YEARLY_PRICES.get(key, 0) or 0)


def format_bdt_amount(amount: int | float) -> str:
    try:
        value = int(round(float(amount or 0)))
    except Exception:
        value = 0
    return f"{value:,}"


def _safe_score(value) -> int:
    try:
        return max(0, min(100, int(value or 0)))
    except Exception:
        return 0


def get_latest_offer(session_id: str, bot_type: str = "sales", package_key: str = "", context_prefix: str = ""):
    query = """
        SELECT
            id,
            session_id,
            bot_type,
            package_key,
            offer_percent,
            offer_context,
            offer_step,
            lead_score,
            message_text,
            status,
            created_at,
            updated_at
        FROM lead_offers
        WHERE session_id = ?
          AND bot_type = ?
    """
    params = [session_id, bot_type]

    normalized_package = normalize_package_key(package_key)
    if normalized_package:
        query += " AND package_key = ?"
        params.append(normalized_package)

    if context_prefix:
        query += " AND offer_context LIKE ?"
        params.append(f"{context_prefix}%")

    query += " ORDER BY id DESC LIMIT 1"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        row = cursor.fetchone()

    return dict(row) if row else None


def get_lead_offers(session_id: str, bot_type: str = "sales", limit: int = 50):
    limit = max(min(int(limit or 50), 100), 1)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                id,
                session_id,
                bot_type,
                package_key,
                offer_percent,
                offer_context,
                offer_step,
                lead_score,
                message_text,
                status,
                created_at,
                updated_at
            FROM lead_offers
            WHERE session_id = ?
              AND bot_type = ?
            ORDER BY id DESC
            LIMIT ?
        """, (session_id, bot_type, limit))
        rows = cursor.fetchall()

    return [dict(row) for row in rows]


def create_offer_record(
    session_id: str,
    bot_type: str,
    package_key: str,
    offer_percent: int,
    offer_context: str,
    offer_step: str = "",
    lead_score: int = 0,
    message_text: str = "",
):
    normalized_package = normalize_package_key(package_key)
    percent = int(offer_percent)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO lead_offers (
                session_id,
                bot_type,
                package_key,
                offer_percent,
                offer_context,
                offer_step,
                lead_score,
                message_text,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'offered')
        """, (
            session_id,
            bot_type or "sales",
            normalized_package,
            percent,
            offer_context,
            offer_step,
            _safe_score(lead_score),
            message_text,
        ))
        conn.commit()
        return cursor.lastrowid


def calculate_discounted_yearly_total(package_key: str, offer_percent: int) -> int:
    yearly_price = package_yearly_price(package_key)
    try:
        percent = max(0, min(100, int(offer_percent or 0)))
    except Exception:
        percent = 0
    if yearly_price <= 0:
        return 0
    return int(round(yearly_price * (100 - percent) / 100.0))


def get_latest_effective_offer(session_id: str, bot_type: str = "sales", package_key: str = ""):
    latest = get_latest_offer(
        session_id=session_id,
        bot_type=bot_type,
        package_key=package_key,
    )
    if latest:
        return latest

    offers = get_lead_offers(session_id, bot_type=bot_type, limit=10)
    return offers[0] if offers else None


def build_discounted_offer_total_reply(
    session_id: str,
    package_key: str,
    bot_type: str = "sales",
) -> tuple[str, dict] | tuple[str, None]:
    key = normalize_package_key(package_key)
    latest = get_latest_effective_offer(session_id, bot_type=bot_type, package_key=key)
    if not latest:
        return "", None

    effective_package = normalize_package_key(latest.get("package_key") or key)
    yearly_price = package_yearly_price(effective_package)
    if yearly_price <= 0:
        return "", None

    try:
        percent = int(latest.get("offer_percent") or 0)
    except Exception:
        percent = 0
    discounted_total = calculate_discounted_yearly_total(effective_package, percent)
    label = package_label(effective_package)
    message = (
        f"জি 🙂 *{label} yearly* প্যাকেজের regular price *{format_bdt_amount(yearly_price)} টাকা*। "
        f"আপনাকে যে *{percent}% offer* বলা হয়েছে, সেটা ধরলে total হবে *{format_bdt_amount(discounted_total)} টাকা*।"
    )
    return message, {
        "package_key": effective_package,
        "package_label": label,
        "yearly_price": yearly_price,
        "offer_percent": percent,
        "discounted_total": discounted_total,
        "offer": latest,
    }


def choose_yearly_offer_percent(session_id: str, package_key: str, lead_score: int = 0) -> int:
    key = normalize_package_key(package_key) or "basic"
    minimum, maximum = PACKAGE_OFFER_RANGES.get(key, PACKAGE_OFFER_RANGES["basic"])
    score = _safe_score(lead_score)

    if score >= 85:
        candidate = minimum + 15
    elif score >= 70:
        candidate = minimum + 10
    elif score >= 50:
        candidate = minimum + 5
    else:
        candidate = minimum

    latest = get_latest_offer(
        session_id=session_id,
        bot_type="sales",
        package_key=key,
        context_prefix="yearly_live",
    )
    if latest:
        try:
            candidate = max(candidate, int(latest.get("offer_percent") or 0) + 5)
        except Exception:
            pass

    return max(minimum, min(maximum, candidate))


def choose_followup_offer_percent(step: str, lead_score: int = 0) -> int:
    score = _safe_score(lead_score)
    normalized_step = normalize_text(step or "").lower()

    if normalized_step == "2d":
        if score >= 75:
            return 60
        if score >= 45:
            return 55
        return 50
    if normalized_step == "4d":
        if score >= 75:
            return 50
        if score >= 45:
            return 45
        return 40
    if normalized_step == "1w":
        if score >= 75:
            return 40
        if score >= 45:
            return 35
        return 30

    return FOLLOWUP_OFFER_RANGE[0]


def build_live_yearly_offer_reply(
    session_id: str,
    package_key: str,
    lead_score: int = 0,
) -> tuple[str, int]:
    key = normalize_package_key(package_key) or "basic"
    label = package_label(key)
    percent = choose_yearly_offer_percent(session_id, key, lead_score=lead_score)
    message = (
        f"আমি বুঝতে পারছি 🙂 monthly package-এ normally offer দেওয়া যায় না। "
        f"তবে আপনি যদি *{label} yearly* নিতে চান, আমি আপনার জন্য personally "
        f"*{percent}% special offer* manage করে দিতে পারি, শুধু আপনার জন্য। "
        "আপনি চাইলে আমি offer সহ yearly totalটা হিসাব করে বলি।"
    )
    create_offer_record(
        session_id=session_id,
        bot_type="sales",
        package_key=key,
        offer_percent=percent,
        offer_context="yearly_live",
        offer_step="negotiation",
        lead_score=lead_score,
        message_text=message,
    )
    return message, percent


def build_followup_offer_message(
    session_id: str,
    package_key: str,
    step: str,
    lead_score: int = 0,
) -> tuple[str, int]:
    key = normalize_package_key(package_key) or "basic"
    label = package_label(key)
    percent = choose_followup_offer_percent(step, lead_score=lead_score)
    normalized_step = normalize_text(step or "").lower()

    if normalized_step == "2d":
        message = (
            f"ভাইজান, আপনার জন্য *{label} yearly* প্যাকেজে আজকে শুধু আপনার জন্য "
            f"*{percent}% special offer* রাখা হয়েছে। এমন offer বারবার পাওয়া যায় না—"
            "আজকের মধ্যে শুরু করলে সবচেয়ে সাশ্রয়ীভাবে website দিয়ে business grow করার সুযোগ থাকবে।"
        )
    elif normalized_step == "4d":
        message = (
            f"ভাইজান, আগের special offerটা কিন্তু কমে গেছে। এখন *{label} yearly* প্যাকেজে "
            f"*{percent}% offer* manage করা যাবে। সুযোগটা হাতছাড়া হওয়ার আগে চাইলে আজই next step শুরু করা যায়।"
        )
    else:
        message = (
            f"শেষবার জানাচ্ছি ভাইজান, *{label} yearly* প্যাকেজে আপনার জন্য last chance হিসেবে "
            f"*{percent}% offer* রাখা যাচ্ছে। এরপর আর এই offer থাকবে না, পরে করলে regular price-ই লাগবে।"
        )

    return message, percent


def record_followup_offer_if_needed(plan: dict, lead: dict | None, message_text: str) -> int | None:
    reason = normalize_text((plan or {}).get("reason") or "").lower()
    note = normalize_text((plan or {}).get("note") or "")
    if reason != "scenario_followup" or "scenario=price_discussion" not in note:
        return None

    step = ""
    for part in note.split(";"):
        if part.strip().startswith("step="):
            step = part.split("=", 1)[1].strip()
            break
    if step not in {"2d", "4d", "1w"}:
        return None

    session_id = (plan or {}).get("session_id") or ""
    lead = lead or {}
    package_key = normalize_package_key(lead.get("suggested_package") or "")
    memory_score = None
    if not package_key:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT suggested_package, lead_score
                FROM lead_memory
                WHERE session_id = ?
                  AND bot_type = ?
                LIMIT 1
            """, (session_id, (plan or {}).get("bot_type") or "sales"))
            row = cursor.fetchone()
        package_key = normalize_package_key(row["suggested_package"] if row else "")
        memory_score = row.get("lead_score") if row else None
    lead_score = _safe_score(lead.get("lead_score") or memory_score)
    percent = choose_followup_offer_percent(step, lead_score=lead_score)
    return create_offer_record(
        session_id=session_id,
        bot_type=(plan or {}).get("bot_type") or "sales",
        package_key=package_key or "basic",
        offer_percent=percent,
        offer_context="followup_price_offer",
        offer_step=step,
        lead_score=lead_score,
        message_text=message_text,
    )
