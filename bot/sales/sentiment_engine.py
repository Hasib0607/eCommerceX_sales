"""
Sentiment & Hesitation Engine.

Implements:
- #2  Lead Temperature Escalation (style change per temp)
- #28 Sentiment Detection (frustrated vs excited → tone)
- #29 Hesitation Detector + Score ("ready but stuck")
- #40 Response Time as Lead Signal (fast reply = hot)
- #47 Exit Intent Detection ("ধন্যবাদ" / "পরে দেখি")
- #49 Multi-session Continuity hint
- #52 Message Mirroring (short msg → short reply)
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from bot.utils import normalize_text

# ── Sentiment Detection (#28) ─────────────────────────────────────────────────

_FRUSTRATED_PATTERNS = [
    r"বিরক্ত",
    r"ঝামেলা|jhame?la",
    r"পারছি\s*না|parchi\s*na",
    r"কঠিন|kothin",
    r"বুঝতে\s*পারছি\s*না",
    r"সমস্যা\s*হচ্ছে",
    r"কাজ\s*করছে\s*না",
    r"না\s*হচ্ছে",
    r"নিরাশ",
    r"failure|fail",
    r"হতাশ",
    r"রাগ|angry|upset",
]

_EXCITED_PATTERNS = [
    r"দারুণ|সুন্দর|excellent|wow|amazing",
    r"পছন্দ|পছন্দ\s*হয়েছে",
    r"interested|আগ্রহী",
    r"good|ভালো|great",
    r"নিচ্ছি|নেব|নিব|নেওয়া",
    r"শুরু\s*করব|শুরু\s*করছি",
    r"ready|রেডি",
    r"সাথে\s*আছি",
    r"হ্যাঁ|ji|জি\b",
    r"okay|ok|ওকে",
    r"চাই|want",
    r"হবে|করব|নেব",
]

_NEUTRAL_PATTERNS = [
    r"ঠিক\s*আছে",
    r"দেখি",
    r"ভাবব",
    r"পরে",
    r"hmm|হুম",
    r"আচ্ছা",
]


def detect_sentiment(user_text: str, history: list[dict] | None = None) -> str:
    """Returns 'frustrated', 'excited', 'neutral', or 'unknown'."""
    text = normalize_text(user_text or "").lower()
    recent_text = text
    if history:
        for msg in (history or [])[-3:]:
            if normalize_text(msg.get("role") or "") == "user":
                recent_text += " " + normalize_text(msg.get("content") or "").lower()

    frustrated_hits = sum(1 for p in _FRUSTRATED_PATTERNS if re.search(p, recent_text, re.IGNORECASE))
    excited_hits = sum(1 for p in _EXCITED_PATTERNS if re.search(p, recent_text, re.IGNORECASE))

    if frustrated_hits >= 2 or (frustrated_hits >= 1 and excited_hits == 0):
        return "frustrated"
    if excited_hits >= 2 or (excited_hits >= 1 and frustrated_hits == 0):
        return "excited"
    if any(re.search(p, text, re.IGNORECASE) for p in _NEUTRAL_PATTERNS):
        return "neutral"
    return "unknown"


SENTIMENT_TONE_HINTS = {
    "frustrated": (
        "Customer frustrated মনে হচ্ছে। Tone: empathetic, slow down, apologize করুন যদি কিছু unclear ছিল। "
        "Sales push একদম কম রাখুন। আগে সমস্যা solve করুন।"
    ),
    "excited": (
        "Customer excited বা positive। Tone: energetic, confident। "
        "এখনই CTA দেওয়ার ভালো সুযোগ — momentum কাজে লাগান।"
    ),
    "neutral": (
        "Customer neutral। Tone: conversational, curious। "
        "একটা engaging question দিয়ে আগ্রহ বাড়ান।"
    ),
    "unknown": "",
}


def get_sentiment_tone_hint(sentiment: str) -> str:
    return SENTIMENT_TONE_HINTS.get(sentiment, "")


# ── Hesitation Detector (#29) ─────────────────────────────────────────────────

_HESITATION_PATTERNS = [
    (r"পরে\s*(?:দেখব|নেব|নিব|জানাব|বলব)", 3),
    (r"\bdekhi\b|দেখি(?!\s*আছে)", 2),
    (r"ভাবছি|ভাবব|chinta|চিন্তা", 2),
    (r"এখন\s*না|not\s*now", 3),
    (r"\blater\b|\bpore\b", 2),
    (r"আরেকটু\s*(?:ভাবি|জানতে\s*চাই)", 2),
    (r"পরিবার|family|বাড়িতে.*বলতে\s*হবে", 3),
    (r"budget.*নেই|টাকা.*নেই", 2),
    (r"কনফার্ম\s*না", 2),
    (r"sure\s*না|নিশ্চিত\s*না", 2),
]

_ENGAGEMENT_PATTERNS = [
    (r"question|জিজ্ঞেস|জানতে\s*চাই", -1),
    (r"হ্যাঁ|ok|okay|ঠিক\s*আছে|জি\b", -2),
    (r"শুরু|start|নিচ্ছি|নেব", -3),
    (r"payment|টাকা\s*দিব|bkash|নগদ", -4),
]


def calculate_hesitation_score(
    user_text: str,
    history: list[dict] | None = None,
    memory: dict | None = None,
) -> int:
    """
    Returns hesitation score 0-100.
    0 = ready to buy, 100 = very hesitant.
    """
    text = normalize_text(user_text or "").lower()
    score = 0

    for pattern, weight in _HESITATION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            score += weight

    for pattern, weight in _ENGAGEMENT_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            score += weight

    if history:
        delay_count = 0
        for msg in (history or [])[-6:]:
            if normalize_text(msg.get("role") or "") != "user":
                continue
            msg_text = normalize_text(msg.get("content") or "").lower()
            if any(re.search(p, msg_text, re.IGNORECASE) for p, _ in _HESITATION_PATTERNS):
                delay_count += 1
        score += delay_count * 2

    memory = memory or {}
    if normalize_text(memory.get("last_objection") or ""):
        score += 5

    return max(0, min(100, score * 10))


def classify_hesitation(score: int) -> str:
    """Returns 'ready', 'mild', 'stuck', or 'cold'."""
    if score <= 10:
        return "ready"
    if score <= 30:
        return "mild"
    if score <= 60:
        return "stuck"
    return "cold"


HESITATION_RESPONSE_HINTS = {
    "ready": "Customer ready মনে হচ্ছে — এখনই closing CTA দিন।",
    "mild": "Mild hesitation — একটা micro-commitment নিন, তারপর soft close।",
    "stuck": (
        "Customer stuck — ready কিন্তু block হয়ে আছে। "
        "Objection bridge ব্যবহার করুন অথবা free trial offer করুন।"
    ),
    "cold": (
        "Customer cold — hard sell কাজ করবে না। "
        "Trust build করুন, FOMO/loss aversion angle দিন, follow-up plan করুন।"
    ),
}


def get_hesitation_hint(score: int) -> str:
    level = classify_hesitation(score)
    return f"[Hesitation: {level} ({score}/100)] {HESITATION_RESPONSE_HINTS[level]}"


# ── Response Time as Lead Signal (#40) ───────────────────────────────────────

def analyze_response_time(
    last_user_message_time: datetime | None,
    previous_user_message_time: datetime | None,
) -> dict:
    """
    Analyzes how quickly the customer responded.
    Returns signal dict with temperature hint.
    """
    if not last_user_message_time or not previous_user_message_time:
        return {"signal": "unknown", "minutes": None}

    delta_minutes = (last_user_message_time - previous_user_message_time).total_seconds() / 60

    if delta_minutes <= 2:
        signal = "very_hot"
        hint = "Customer খুব দ্রুত reply করছে — এখনই active engagement আছে। Hot lead signal।"
    elif delta_minutes <= 10:
        signal = "hot"
        hint = "Customer actively engaged — reply fast আসছে। Strike while iron is hot।"
    elif delta_minutes <= 60:
        signal = "warm"
        hint = "Customer interested — ৬০ মিনিটের মধ্যে reply।"
    elif delta_minutes <= 1440:
        signal = "cooling"
        hint = "১ দিনের মধ্যে reply — mild interest।"
    else:
        signal = "cold"
        hint = "Reply ১ দিনের বেশি পরে — re-engage করা দরকার।"

    return {
        "signal": signal,
        "minutes": round(delta_minutes, 1),
        "hint": hint,
    }


def build_response_time_hint(
    last_user_time: datetime | None = None,
    prev_user_time: datetime | None = None,
    memory: dict | None = None,
) -> str:
    """Internal hint for LLM based on response time."""
    analysis = analyze_response_time(last_user_time, prev_user_time)
    if analysis["signal"] == "unknown":
        return ""
    if analysis["signal"] in ("very_hot", "hot"):
        return f"[Response Time Signal: {analysis['signal']}] {analysis['hint']}"
    return ""


# ── Exit Intent Detection (#47) ───────────────────────────────────────────────

_EXIT_INTENT_PATTERNS = [
    r"ধন্যবাদ(?!\s*(?:ভাইজান|আপু|আপনাকে\s*জানাব))",
    r"thankyou|thank\s*you",
    r"পরে\s*(?:দেখব|নেব|নিব|যোগাযোগ\s*করব)",
    r"আর\s*(?:লাগবে\s*না|দরকার\s*নেই)",
    r"ঠিক\s*আছে\s*রাখুন",
    r"বাই|bye|goodbye",
    r"আপাতত\s*(?:না|রাখি)",
    r"পরে\s*কথা\s*বলব",
]

EXIT_INTENT_RESPONSES = [
    (
        "অবশ্যই! আপনার সময়ের জন্য ধন্যবাদ। 🙏 "
        "একটু বলি — আমাদের ৩ দিনের free trial আছে, কোনো commitment ছাড়াই দেখতে পারবেন। "
        "যখন ready হবেন, আমি এখানেই আছি।"
    ),
    (
        "ঠিক আছে, কোনো সমস্যা নেই! 😊 "
        "যখন মনে হয় শুরু করবেন, এখানেই পাবেন আমাকে। "
        "মনে রাখবেন — ৩ দিনের free trial আছে, দেখে তারপর decide করতে পারবেন।"
    ),
    (
        "বুঝলাম। ভাবার সময় নিন। 🙂 "
        "তবে একটা কথা — এখন এই offer যা আছে, এটা সীমিত সময়ের। "
        "Ready হলে আমাকে বলুন।"
    ),
]


def detect_exit_intent(user_text: str) -> bool:
    """True when customer shows exit/goodbye intent."""
    text = normalize_text(user_text or "").lower()
    return any(re.search(p, text, re.IGNORECASE) for p in _EXIT_INTENT_PATTERNS)


def get_exit_intent_response(session_id: str = "") -> str:
    idx = sum(ord(c) for c in (session_id or "a")) % len(EXIT_INTENT_RESPONSES)
    return EXIT_INTENT_RESPONSES[idx]


def build_exit_intent_hint(user_text: str, session_id: str = "") -> str:
    """Internal hint for LLM when exit intent is detected."""
    if not detect_exit_intent(user_text):
        return ""
    response = get_exit_intent_response(session_id)
    return (
        f"[Exit Intent Detected] Customer বিদায় নিতে চাইছেন।\n"
        f"করণীয়: last-chance offer দিন। Free trial mention করুন।\n"
        f"Suggestion: {response}"
    )


# ── Lead Temperature Style (#2) ───────────────────────────────────────────────

TEMPERATURE_STYLE_HINTS = {
    "hot": (
        "[Lead Temperature: HOT] 🔥 Customer কেনার কাছাকাছি।\n"
        "Style: urgent, confident, direct। Discovery কম করুন।\n"
        "Priority: payment info দিন, CTA দিন, friction কমান।\n"
        "একটাও unnecessary question করবেন না।"
    ),
    "warm": (
        "[Lead Temperature: WARM] Customer interested কিন্তু এখনো সিদ্ধান্ত নেয়নি।\n"
        "Style: value-focused, proof দিন, soft CTA।\n"
        "একটা micro-commitment নিন — তারপর close।"
    ),
    "cold": (
        "[Lead Temperature: COLD] Customer এখনো early stage-এ।\n"
        "Style: relationship-first, educational, no hard sell।\n"
        "Trust build করুন, need discover করুন, follow-up plan করুন।"
    ),
}


def get_temperature_style_hint(temperature: str) -> str:
    return TEMPERATURE_STYLE_HINTS.get(temperature, "")


# ── Message Mirroring (#52) ───────────────────────────────────────────────────

def detect_message_length_style(user_text: str) -> str:
    """Returns 'short', 'medium', or 'long' based on customer message length."""
    text = normalize_text(user_text or "")
    word_count = len(text.split())
    if word_count <= 5:
        return "short"
    if word_count <= 20:
        return "medium"
    return "long"


def build_mirroring_hint(user_text: str) -> str:
    """Internal hint to mirror customer's message length style."""
    style = detect_message_length_style(user_text)
    if style == "short":
        return "[Message Mirroring] Customer ছোট message দিচ্ছেন — reply-ও short রাখুন (2-3 line max)।"
    if style == "long":
        return "[Message Mirroring] Customer বিস্তারিত লিখছেন — আপনিও detail দিতে পারেন।"
    return ""


# ── Multi-session Continuity (#49) ────────────────────────────────────────────

def build_continuity_hint(memory: dict, gap_hours: float = 0) -> str:
    """
    When customer returns after a gap, remind LLM of where they left off.
    """
    if gap_hours < 1:
        return ""

    stage = normalize_text(memory.get("sales_stage") or "")
    bt = normalize_text(memory.get("business_type") or "")
    pkg = normalize_text(memory.get("suggested_package") or "")
    objection = normalize_text(memory.get("last_objection") or "")

    if not any([stage, bt, pkg]):
        return ""

    lines = ["[Multi-session Continuity] Customer আবার এসেছেন।"]
    if gap_hours >= 24:
        lines.append(f"Gap: {gap_hours:.0f} ঘণ্টা — হালকা করে pickup করুন।")
    else:
        lines.append(f"Gap: {gap_hours:.0f} ঘণ্টা।")

    if bt:
        lines.append(f"আগের context: {bt} business নিয়ে কথা হয়েছিল।")
    if pkg:
        lines.append(f"Suggested package: {pkg.title()}।")
    if objection:
        lines.append(f"Last objection: {objection} — এটা address করুন।")
    if stage:
        lines.append(f"Stage: {stage} — এখান থেকে continue করুন।")

    lines.append("এখান থেকেই pick up করুন — পুরো ইতিহাস repeat করবেন না।")
    return "\n".join(lines)


# ── Question-first Rule (#54) ─────────────────────────────────────────────────

def detect_direct_question(user_text: str) -> bool:
    """True when customer is directly asking a question."""
    text = normalize_text(user_text or "").lower()
    return bool(re.search(r"\?|কি\b|কী\b|কেন\b|কোন\b|কীভাবে|কিভাবে|কখন|কতটুকু|কত\b|আছে\s*কি", text))


def build_question_first_hint(user_text: str) -> str:
    """If customer asks a question, answer it first before sales."""
    if detect_direct_question(user_text):
        return "[Question-first Rule] Customer প্রশ্ন করেছে — আগে সেটার direct answer দিন, তারপর sales।"
    return ""
