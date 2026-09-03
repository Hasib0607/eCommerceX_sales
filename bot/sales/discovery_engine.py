"""
SPIN Discovery Engine — Situation → Problem → Implication → Need

Implements:
- #1  Discovery Checklist Engine (SPIN, 2-path, ordered info fill)
- #7  BANT Qualification (Budget, Authority, Need, Timeline)
"""
from __future__ import annotations

import re
from bot.utils import normalize_text

# ── Path detection ────────────────────────────────────────────────────────────

_NEW_BUSINESS_PATTERNS = [
    r"নতুন\s*(?:ব্যবসা|উদ্যোগ|উদ্যোক্তা|start|শুরু)",
    r"এখনো\s*(?:শুরু|করিনি|করা\s*হয়নি)",
    r"শুরু\s*করতে\s*চাই",
    r"নতুন\s*করে\s*শুরু",
    r"প্রথমবার",
    r"first\s*time",
    r"just\s*start",
    r"new\s*business",
    r"নতুন\s*online",
    r"online\s*আসতে\s*চাই",
    r"online-এ\s*আসব",
    r"online\s*করব",
]

_EXISTING_BUSINESS_PATTERNS = [
    r"ইতিমধ্যে\s*(?:আছে|করি|বিক্রি|online)",
    r"already\s*(?:online|selling|করছি|চলছে)",
    r"এখন\s*(?:facebook|ফেসবুক).*(?:এ বিক্রি|বিক্রি\s*করি|চলছে)",
    r"(?:facebook|ফেসবুক)\s*(?:page|পেজ)?\s*(?:আছে|থেকে|দিয়ে)",
    r"(?:পুরনো|আগে\s*থেকে)\s*ব্যবসা",
    r"চলছে",
    r"করছি\s*(?:এখন|আগে\s*থেকে)",
    r"website\s*(?:আছে|ছিল|নেই)",
    r"নিজের\s*(?:site|website|ওয়েবসাইট)",
]

_AUTHORITY_PATTERNS = [
    r"(?:বাবা|মা|ভাই|বোন|স্বামী|পার্টনার|partner|দেখে|জিজ্ঞেস)\s*(?:করতে হবে|কে\s*বলতে হবে|সাথে\s*কথা)",
    r"(?:owner|মালিক)\s*(?:অন্য|আমি\s*না)",
    r"(?:আমি|নিজে)\s*সিদ্ধান্ত\s*নিতে\s*(?:পারব না|পারি না)",
    r"দেখে\s*(?:বলব|জানাব)",
    r"অন্যজন",
    r"(?:boss|বস|director)\s*(?:দেখবে|বলবে)",
]

_BUDGET_PATTERNS = [
    r"(?:budget|বাজেট)\s*(?:কম|নেই|সমস্যা|টাইট)",
    r"(?:কত|খরচ|দাম)\s*(?:লাগবে|হবে|পড়বে)",
    r"(?:monthly|মাসিক|বার্ষিক)\s*(?:কত|দাম|price)",
    r"(?:afford|পারব|দিতে\s*পারব)",
    r"sস্বল্প\s*বাজেট",
]

_TIMELINE_PATTERNS = [
    r"(?:কখন|কবে|কত\s*দিনে)\s*(?:শুরু|হবে|নেব|করব)",
    r"(?:এখন|এখনই|আজ|তাড়াতাড়ি)\s*(?:শুরু|নিতে\s*চাই)",
    r"(?:next|পরের)\s*(?:week|month|মাস|সপ্তাহ)",
    r"ঈদের\s*আগে",
    r"সিজনের\s*আগে",
    r"পরে\s*(?:নেব|দেখব|ভাবব)",
    r"এখন\s*না",
]

_SELLING_METHOD_PATTERNS = [
    r"(?:facebook|ফেসবুক)\s*(?:page|পেজ|seller|থেকে)",
    r"(?:offline|অফলাইন|দোকান|shop)\s*(?:আছে|থেকে|বিক্রি)",
    r"(?:online|অনলাইন)\s*(?:only|শুধু|করি)",
    r"(?:instagram|ইনস্টাগ্রাম)",
    r"ঘরে\s*(?:বসে|থেকে)\s*(?:বিক্রি|করি)",
    r"delivery\s*(?:দিই|দিই|করি)",
    r"wholesale",
    r"retailer",
    r"reseller",
]


def detect_business_path(user_text: str, history: list[dict] | None = None) -> str:
    """Returns 'new', 'existing', or '' (unknown)."""
    all_text = normalize_text(user_text).lower()
    if history:
        for msg in (history or [])[-6:]:
            if normalize_text(msg.get("role") or "") == "user":
                all_text += " " + normalize_text(msg.get("content") or "").lower()

    if any(re.search(p, all_text, re.IGNORECASE) for p in _NEW_BUSINESS_PATTERNS):
        return "new"
    if any(re.search(p, all_text, re.IGNORECASE) for p in _EXISTING_BUSINESS_PATTERNS):
        return "existing"
    return ""


def detect_decision_maker_issue(user_text: str) -> bool:
    """True when customer indicates they are NOT the sole decision maker."""
    text = normalize_text(user_text).lower()
    return any(re.search(p, text, re.IGNORECASE) for p in _AUTHORITY_PATTERNS)


def detect_budget_signal(user_text: str) -> bool:
    text = normalize_text(user_text).lower()
    return any(re.search(p, text, re.IGNORECASE) for p in _BUDGET_PATTERNS)


def detect_timeline_signal(user_text: str) -> str:
    """Returns 'urgent', 'delayed', or ''."""
    text = normalize_text(user_text).lower()
    urgent = [r"এখন|এখনই|আজ|তাড়াতাড়ি|asap|immediately|ঈদের\s*আগে|সিজনের\s*আগে"]
    delayed = [r"পরে|later|next\s*month|পরের\s*মাস|ভাবব|দেখব|এখন\s*না"]
    if any(re.search(p, text, re.IGNORECASE) for p in urgent):
        return "urgent"
    if any(re.search(p, text, re.IGNORECASE) for p in delayed):
        return "delayed"
    return ""


def detect_selling_method(user_text: str) -> str:
    """Returns 'facebook', 'offline', 'online_only', or ''."""
    text = normalize_text(user_text).lower()
    if re.search(r"facebook|ফেসবুক", text):
        return "facebook"
    if re.search(r"offline|অফলাইন|দোকান|shop", text):
        return "offline"
    if re.search(r"online.*only|শুধু.*online|ঘরে.*বসে", text):
        return "online_only"
    return ""


# ── SPIN stage resolution ─────────────────────────────────────────────────────

def resolve_spin_stage(memory: dict) -> str:
    """
    Returns current SPIN stage based on what we know.
    Stages: situation → problem → implication → need → solution
    """
    bt = normalize_text(memory.get("business_type") or "")
    sku = memory.get("sku_count")
    selling = normalize_text(memory.get("selling_method") or "")
    pain = normalize_text(memory.get("pain_point") or "")
    pkg = normalize_text(memory.get("suggested_package") or "")

    if pkg:
        return "solution"
    if pain or bt and sku:
        return "implication"
    if bt or selling:
        return "problem"
    return "situation"


# ── Discovery checklist hint ──────────────────────────────────────────────────

_NEW_PATH_QUESTIONS = {
    "business_type": "ব্যবসা কী ধরনের? (পোশাক, খাবার, ইলেকট্রনিক্স ইত্যাদি)",
    "sku_count": "কতটা পণ্য/আইটেম থাকবে প্রায়?",
    "selling_method": "এখন কোথায় বিক্রি করছেন বা করতে চাইছেন?",
    "timeline": "কবে নাগাদ শুরু করতে চাইছেন?",
}

_EXISTING_PATH_QUESTIONS = {
    "business_type": "ব্যবসাটা কোন ক্যাটাগরির? (পোশাক/ফুড/ইলেকট্রনিক্স)",
    "sku_count": "এখন প্রায় কতটা পণ্য আছে?",
    "selling_method": "এখন মূলত কোথায় বিক্রি করছেন? Facebook, offline নাকি অন্য কোথাও?",
    "pain_point": "এখন সবচেয়ে বড় সমস্যা কোনটা? (ম্যানেজমেন্ট, payment, delivery ইত্যাদি)",
}


def build_discovery_hint_block(memory: dict, business_path: str = "") -> str:
    """
    Returns an internal hint block for the LLM about what discovery
    information is still missing and what the next question should be.
    """
    path = business_path or normalize_text(memory.get("business_path") or "")
    bt = normalize_text(memory.get("business_type") or "")
    sku = memory.get("sku_count")
    selling = normalize_text(memory.get("selling_method") or "")
    pain = normalize_text(memory.get("pain_point") or "")
    pkg = normalize_text(memory.get("suggested_package") or "")
    bant_authority = memory.get("bant_authority_confirmed")
    bant_timeline = normalize_text(memory.get("bant_timeline") or "")

    lines = []

    if pkg:
        return ""

    spin_stage = resolve_spin_stage(memory)
    lines.append(f"[Discovery SPIN stage: {spin_stage}]")

    if path == "new":
        lines.append("Path: নতুন ব্যবসা/উদ্যোক্তা — goal হলো basic need বুঝে quickest path to launch দেখানো।")
        q_map = _NEW_PATH_QUESTIONS
    elif path == "existing":
        lines.append("Path: আগে থেকে ব্যবসা আছে — goal হলো current pain বুঝে eBitans-এ migrate বা add করার value দেখানো।")
        q_map = _EXISTING_PATH_QUESTIONS
    else:
        q_map = _NEW_PATH_QUESTIONS

    missing = []
    if not bt:
        missing.append(("business_type", q_map.get("business_type", "ব্যবসার ধরন?")))
    if not sku:
        missing.append(("sku_count", q_map.get("sku_count", "পণ্য সংখ্যা?")))
    if not selling:
        missing.append(("selling_method", q_map.get("selling_method", "বিক্রির পদ্ধতি?")))
    if path == "existing" and not pain:
        missing.append(("pain_point", q_map.get("pain_point", "সবচেয়ে বড় সমস্যা?")))

    if missing:
        next_key, next_q = missing[0]
        lines.append(f"পরবর্তী Discovery প্রশ্ন (একটাই করুন — শুধু তখন করুন যখন customer কোনো specific topic নিয়ে কথা বলছে না): {next_q}")
        lines.append("সতর্কতা: customer যদি delivery, SMS, payment, order count, courier বা অন্য specific বিষয়ে কথা বলে থাকে, তাহলে এই discovery question এখনই করবেন না — আগে সেই topic-এর উত্তর দিন।")
        if len(missing) > 1:
            remaining = [k for k, _ in missing[1:]]
            lines.append(f"এরপর জানতে হবে: {', '.join(remaining)}")
    else:
        lines.append("Discovery info: সব key তথ্য জানা আছে। এবার package/solution-এ move করুন।")

    if not bant_authority and spin_stage in ("implication", "solution"):
        lines.append("BANT Authority: কে সিদ্ধান্ত নেবেন সেটা confirm করুন (আপনি কি নিজেই সিদ্ধান্ত নেবেন?)")
    if not bant_timeline and spin_stage == "solution":
        lines.append("BANT Timeline: কখন শুরু করতে চান সেটা জানুন — urgency তৈরির সুযোগ।")

    return "\n".join(lines)


# ── BANT summary block ────────────────────────────────────────────────────────

def build_bant_summary(memory: dict) -> dict:
    """Returns BANT status dict for context building."""
    return {
        "budget": "known" if memory.get("sku_count") else "unknown",
        "authority": "confirmed" if memory.get("bant_authority_confirmed") else "unknown",
        "need": "identified" if memory.get("business_type") and memory.get("sku_count") else "partial",
        "timeline": normalize_text(memory.get("bant_timeline") or "unknown"),
    }


# ── Shareable summary card for 3rd-party decision makers ─────────────────────

def build_decision_maker_summary_card(memory: dict, agent_name: str = "eBitans Sales") -> str:
    """
    Generates a clean, forwardable summary for customers who need to show
    it to a family member or business partner (#6 Decision Maker Qualification).
    """
    pkg = normalize_text(memory.get("suggested_package") or "")
    bt = normalize_text(memory.get("business_type") or "")
    sku = memory.get("sku_count")
    stage = normalize_text(memory.get("sales_stage") or "")

    if not pkg and stage not in ("package_recommended", "price_discussed", "hot_lead"):
        return ""

    lines = [
        "📋 *eBitans — সংক্ষিপ্ত তথ্য (শেয়ার করার জন্য)*",
        "",
        f"*সার্ভিস:* AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট",
        f"*ব্যবসার ধরন:* {bt or 'আপনার ব্যবসা'}",
    ]
    if sku:
        lines.append(f"*পণ্য সংখ্যা:* {sku}টি পর্যন্ত")
    if pkg:
        lines.append(f"*প্রস্তাবিত প্যাকেজ:* {pkg.title()}")
        lines.append("*Offer details:* representative call-এ পরিষ্কারভাবে জানানো হবে")
    lines += [
        "",
        "*কী পাবেন:* নিজস্ব ওয়েবসাইট, প্রোডাক্ট ম্যানেজমেন্ট, অর্ডার ট্র্যাকিং,",
        "পেমেন্ট গেটওয়ে, কুরিয়ার ইন্টিগ্রেশন, ৩ দিন ফ্রি ট্রায়াল।",
        "",
        f"*যোগাযোগ:* {agent_name} — WhatsApp-এই আমাদের সাথে কথা বলুন।",
    ]
    return "\n".join(lines)
