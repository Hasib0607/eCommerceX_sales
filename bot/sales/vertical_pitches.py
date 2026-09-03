"""
Vertical Pitches, Seasonal Awareness, Competitor Counter-Arguments.

Implements:
- #17 Loss Aversion Messaging
- #21 Facebook Ownership Objection
- #23 Business Vertical Pitches (পোশাক/খাবার/ইলেকট্রনিক্স etc.)
- #24 Seasonal Campaign Awareness (ঈদ, রমজান, পূজা, নববর্ষ)
- #25 Competitor-specific Counter Args (Shopify, WooCommerce, Wix)
- #44 Reciprocity Hook
- #45 ROI Calculator
- #46 Objection Pre-emption
"""
from __future__ import annotations

import re
from datetime import date
from bot.utils import normalize_text

# ── Business Vertical Pitches (#23) ──────────────────────────────────────────

VERTICAL_PITCHES = {
    "fashion": {
        "pain": "Facebook-এ পোশাক বিক্রি করলে comment manage করতে করতে দিন যায়, order miss হয়।",
        "solution": "eBitans-এ customer নিজেই size, color choose করে order দেয়, আপনার শুধু dispatch করতে হয়।",
        "proof_hook": "আমাদের fashion seller-রা eBitans-এ এসে monthly order ২-৩ গুণ বেড়েছে বলছেন।",
        "killer_feature": "Size chart, product variant (size/color), COD + bKash — সব এক জায়গায়।",
        "urgency": "ঈদের season-এ যারা নিজের website থেকে sell করছেন তারা Facebook-এর চেয়ে বেশি earn করছেন।",
    },
    "food": {
        "pain": "খাবার বিক্রিতে freshness আর delivery timing critical — Facebook-এ manage করা কঠিন।",
        "solution": "eBitans-এ pre-order, delivery slot, SMS notification — সব automatic।",
        "proof_hook": "Home chef থেকে শুরু করে organic food brand — সবাই eBitans-এ manage করছেন।",
        "killer_feature": "Order SMS notification, delivery slot, COD + advance payment — delivery error কমে।",
        "urgency": "রমজান/ঈদে যারা website থেকে sell করেন তারা ৩-৪ গুণ বেশি order পান।",
    },
    "electronics": {
        "pain": "Electronics-এ fake order আর payment নিয়ে ঝামেলা সবচেয়ে বেশি।",
        "solution": "eBitans-এ Courier Fraud Check দিয়ে fake customer চেনা যায়, advance payment নেওয়া যায়।",
        "proof_hook": "Electronics seller-রা eBitans-এ এসে fake return ৬০-৭০% কমিয়েছেন।",
        "killer_feature": "Fraud Check, Advance Payment Module, stock management, variant (color/storage)।",
        "urgency": "Tech product যারা website থেকে sell করেন তারা professional দেখায়, trust বাড়ে।",
    },
    "cosmetics": {
        "pain": "Beauty product-এ দেখনা-দেখি বেশি, Facebook-এ product details দেওয়া ঝামেলার।",
        "solution": "eBitans-এ product description, image gallery, ingredient list — সব সুন্দরভাবে দেখানো যায়।",
        "proof_hook": "বাংলাদেশে অনেক beauty brand eBitans দিয়ে professional look পেয়েছে।",
        "killer_feature": "Product image gallery, SEO (Google-এ দেখা যায়), Instagram link।",
        "urgency": "Beauty market-এ brand presence সবচেয়ে important — এখনই নিজের website না হলে competitor এগিয়ে যাবে।",
    },
    "agro": {
        "pain": "কৃষি পণ্য seasonal — Facebook-এ year-round customer ধরে রাখা কঠিন।",
        "solution": "eBitans-এ newsletter, offer, campaign — বছর জুড়ে customer engage থাকে।",
        "proof_hook": "Organic farm থেকে শুরু করে nursery — eBitans-এ এসে direct customer বাড়ছে।",
        "killer_feature": "Newsletter signup, campaign, SEO — seasonal product বছরজুড়ে sell করা যায়।",
        "urgency": "কৃষি product-এ trust সবচেয়ে important — নিজের website না থাকলে customer hesitate করে।",
    },
    "service": {
        "pain": "Service business-এ appointment, booking, payment নেওয়া manually করতে হয়।",
        "solution": "eBitans Booking System-এ customer নিজেই slot book করে, payment দেয়।",
        "proof_hook": "Salon, clinic, tutor — সবাই eBitans Booking System-এ এসে time save করছেন।",
        "killer_feature": "Booking System, advance payment, appointment SMS notification।",
        "urgency": "Service business-এ যার system ভালো সে বেশি trust পায়।",
    },
    "general": {
        "pain": "Facebook-এ বিক্রি করলে order, payment, delivery সব manually manage করতে হয়।",
        "solution": "eBitans-এ সব একটা dashboard থেকে manage হয় — order থেকে delivery পর্যন্ত।",
        "proof_hook": "হাজারো business eBitans-এ এসে সময় বাঁচিয়ে বেশি বিক্রি করছে।",
        "killer_feature": "Order management, payment gateway, courier integration — সব এক জায়গায়।",
        "urgency": "Online market বাড়ছে — এখন website না করলে পিছিয়ে পড়বেন।",
    },
}


def get_vertical_pitch(business_type: str) -> dict:
    """Returns pitch dict for a given business type."""
    bt = normalize_text(business_type or "").lower()
    for key in VERTICAL_PITCHES:
        if key != "general" and key in bt:
            return VERTICAL_PITCHES[key]
    return VERTICAL_PITCHES["general"]


def build_vertical_pitch_hint(memory: dict) -> str:
    """Internal hint block for LLM with vertical-specific angles."""
    bt = normalize_text(memory.get("business_type") or "")
    if not bt:
        return ""
    pitch = get_vertical_pitch(bt)
    lines = [
        f"[Vertical Pitch — {bt}]",
        f"Pain: {pitch['pain']}",
        f"Solution angle: {pitch['solution']}",
        f"Killer feature: {pitch['killer_feature']}",
        f"Proof hook: {pitch['proof_hook']}",
        f"Urgency: {pitch['urgency']}",
        "এই angle গুলো conversation-এ naturally blend করুন — list হিসেবে dump করবেন না।",
    ]
    return "\n".join(lines)


# ── Seasonal Campaign Awareness (#24) ─────────────────────────────────────────

SEASONAL_CAMPAIGNS = {
    "eid": {
        "name": "ঈদ",
        "urgency": "ঈদের আগে যারা website ready রাখেন তারা festival sales থেকে সবচেয়ে বেশি benefit পান।",
        "pitch": "ঈদের season-এ online order ৩-৪ গুণ বাড়ে — এখনই website ready না থাকলে এই সুযোগ miss হবে।",
        "cta": "ঈদের আগে setup করতে হলে এখনই শুরু করা দরকার।",
    },
    "ramadan": {
        "name": "রমজান",
        "urgency": "রমজানে খাবার ও lifestyle product-এর demand অনেক বাড়ে।",
        "pitch": "রমজানে online shopping সবচেয়ে বেশি হয় — এখনই website ready রাখুন।",
        "cta": "রমজান শুরুর আগেই setup করুন — ক্রেতার কাছে professional দেখাবেন।",
    },
    "puja": {
        "name": "পূজা",
        "urgency": "পূজার season-এ পোশাক, গহনা, decoration-এর demand বাড়ে।",
        "pitch": "উৎসবের মৌসুমে online presence থাকলে বিক্রি কয়েকগুণ বাড়ে।",
        "cta": "পূজার আগেই website ready করুন।",
    },
    "new_year": {
        "name": "নববর্ষ",
        "urgency": "বাংলা নববর্ষে brand presence দেখানোর সুযোগ — special offer দিয়ে বিক্রি বাড়ান।",
        "pitch": "নববর্ষে প্রথমবার online launch করলে attention পাওয়া সহজ।",
        "cta": "নববর্ষের আগেই launch করুন — নতুন customers পাবেন।",
    },
}


def detect_current_season() -> str:
    """Detects current season based on Bangladeshi calendar (approximate)."""
    today = date.today()
    month = today.month
    if month in (3, 4):
        return "new_year"
    if month in (3, 4, 5, 9, 10):
        return "eid"
    return ""


def detect_season_from_text(text: str) -> str:
    text = normalize_text(text).lower()
    if re.search(r"ঈদ|eid", text):
        return "eid"
    if re.search(r"রমজান|ramadan", text):
        return "ramadan"
    if re.search(r"পূজা|puja|durga", text):
        return "puja"
    if re.search(r"নববর্ষ|pohela|new year|বৈশাখ", text):
        return "new_year"
    return ""


def build_seasonal_hint(memory: dict, user_text: str = "") -> str:
    """Internal seasonal urgency hint for LLM."""
    season = detect_season_from_text(user_text) or normalize_text(memory.get("seasonal_context") or "")
    if not season:
        season = detect_current_season()
    if not season or season not in SEASONAL_CAMPAIGNS:
        return ""
    camp = SEASONAL_CAMPAIGNS[season]
    lines = [
        f"[Seasonal — {camp['name']}]",
        f"Urgency: {camp['urgency']}",
        f"Pitch: {camp['pitch']}",
        f"CTA: {camp['cta']}",
    ]
    return "\n".join(lines)


# ── Facebook Ownership Objection (#21) ───────────────────────────────────────

FACEBOOK_OBJECTION_RESPONSES = [
    (
        "Facebook page দিয়ে ভালোই চলছে — এটা সত্যি। কিন্তু একটু ভাবুন: "
        "Facebook algorithm কাল বদলে গেলে আপনার page-এর reach শূন্য হয়ে যেতে পারে। "
        "আপনার নিজের website মানে নিজের মাটি — কেউ কেড়ে নিতে পারবে না।"
    ),
    (
        "Facebook-এ বিক্রি হচ্ছে — great! কিন্তু Facebook আপনার না, Zuckerberg-এর। "
        "আজ organic reach আছে, কাল নাও থাকতে পারে। "
        "eBitans-এ নিজের website মানে নিজের customer data, নিজের brand — permanent।"
    ),
    (
        "Facebook page দিয়ে অনেকেই শুরু করেন। কিন্তু professional brand হতে হলে নিজের website দরকার। "
        "Facebook বন্ধ হোক বা algorithm বদলাক — আপনার website থাকবেই।"
    ),
]


def get_facebook_objection_response(session_id: str = "") -> str:
    idx = sum(ord(c) for c in (session_id or "a")) % len(FACEBOOK_OBJECTION_RESPONSES)
    return FACEBOOK_OBJECTION_RESPONSES[idx]


# ── Competitor Counter Args (#25) ─────────────────────────────────────────────

COMPETITOR_COUNTERS = {
    "shopify": {
        "pain": "Shopify international pricing model, Bangladeshi payment gateway integration আলাদাভাবে করতে হয়।",
        "counter": "eBitans-এ bKash, Nagad, Rocket, RedX, Pathao built-in — Bangladesh market-এর জন্য all-in-one setup।",
        "killer": "Bangladesh market-এর জন্য specifically তৈরি — local payment, local courier সব ready।",
    },
    "woocommerce": {
        "pain": "WooCommerce free মনে হয় কিন্তু hosting, plugin, developer cost মিলিয়ে অনেক বেশি হয়।",
        "counter": "eBitans-এ সব-in-one — hosting, features, support একটাই subscription-এ।",
        "killer": "Technical knowledge ছাড়াই শুরু করা যায়, developer লাগে না।",
    },
    "wix": {
        "pain": "Wix-এ eCommerce feature limited, Bangladesh-specific payment/courier integration নেই।",
        "counter": "eBitans specifically Bangladesh eCommerce-এর জন্য — local payment, courier সব built-in।",
        "killer": "Wix-এ bKash/Nagad integration করতে হলে custom development লাগবে — extra cost।",
    },
    "wordpress": {
        "pain": "WordPress-এ setup করতে developer লাগে, maintain করতে technical knowledge দরকার।",
        "counter": "eBitans-এ admin panel থেকেই সব করা যায় — coding zero, developer zero।",
        "killer": "৩ দিনের free trial-এ নিজেই দেখুন কতটা সহজ।",
    },
    "facebook": {
        "pain": "Facebook page-এ algorithm depend করতে হয়, order manage manually করতে হয়, customer data নিজের কাছে নেই।",
        "counter": "eBitans-এ নিজের website = নিজের platform, নিজের customer data, algorithm-এর ভয় নেই।",
        "killer": "Facebook থেকে order নিয়ে eBitans-এ manage করুন — দুটো একসাথে চলতে পারে।",
    },
}


def get_competitor_counter(competitor_name: str) -> dict:
    """Returns counter-argument for a specific competitor."""
    name = normalize_text(competitor_name or "").lower()
    for key in COMPETITOR_COUNTERS:
        if key in name:
            return COMPETITOR_COUNTERS[key]
    return {
        "pain": "অন্য platform-এ Bangladesh-specific features সব থাকে না।",
        "counter": "eBitans specifically Bangladesh market-এর জন্য তৈরি।",
        "killer": "Local payment, courier, support সব built-in।",
    }


def detect_competitor_from_text(text: str) -> str:
    text = normalize_text(text).lower()
    for key in COMPETITOR_COUNTERS:
        if re.search(key, text):
            return key
    return ""


def build_competitor_hint(user_text: str, memory: dict) -> str:
    """Internal competitor counter hint for LLM."""
    competitor = detect_competitor_from_text(user_text)
    if not competitor:
        competitor = normalize_text(memory.get("competitor_mentioned") or "")
    if not competitor:
        return ""
    counter = get_competitor_counter(competitor)
    lines = [
        f"[Competitor Counter — {competitor}]",
        f"Their pain: {counter['pain']}",
        f"eBitans counter: {counter['counter']}",
        f"Killer point: {counter['killer']}",
        "Acknowledge তারপর counter করুন — সরাসরি attack না।",
    ]
    return "\n".join(lines)


# ── Loss Aversion Messaging (#17) ─────────────────────────────────────────────

LOSS_AVERSION_MESSAGES = [
    "প্রতিদিন Facebook-এ থাকলে কমপক্ষে {x} জন potential customer হারাচ্ছেন যারা Google-এ search করছেন কিন্তু আপনাকে খুঁজে পাচ্ছেন না।",
    "আপনার competitor-রা যারা ইতিমধ্যে eBitans-এ আছেন, তারা আপনার potential customer পাচ্ছেন।",
    "Facebook algorithm কাল বদলে যেতে পারে — তখন organic reach শূন্য। নিজের website থাকলে এই risk নেই।",
    "প্রতিটা day যা delay হচ্ছে, ততদিনে competitor এগিয়ে যাচ্ছে। এখন শুরু করাই সবচেয়ে কম cost।",
    "Online business-এ SEO benefit পেতে ৩-৬ মাস লাগে — আজ শুরু করলে ৬ মাস পরে Google-এ rank করবেন।",
]


def get_loss_aversion_message(memory: dict, session_id: str = "") -> str:
    idx = sum(ord(c) for c in (session_id or "a")) % len(LOSS_AVERSION_MESSAGES)
    msg = LOSS_AVERSION_MESSAGES[idx]
    return msg.format(x="৫-১০")


def build_loss_aversion_hint(memory: dict, sales_stage: str = "") -> str:
    """Use when customer is delaying or not seeing urgency."""
    if sales_stage not in ("exploring", "qualified", "objection"):
        return ""
    msg = get_loss_aversion_message(memory)
    return f"[Loss Aversion] এই angle টা naturally use করুন: {msg}"


# ── Competitor FOMO (#9) ──────────────────────────────────────────────────────

COMPETITOR_FOMO_MESSAGES = {
    "fashion": "আপনার industry-র পোশাক seller-রা অনেকেই eBitans-এ চলে এসেছেন — branded look পাচ্ছেন।",
    "food": "Food business-এ eBitans use করছেন অনেকে — professional packaging থেকে online order পর্যন্ত।",
    "electronics": "Electronics market-এ যারা website আছে তারা বেশি trust পাচ্ছেন, বেশি sell করছেন।",
    "cosmetics": "Beauty brand যারা eBitans-এ আছেন তারা Instagram-এর সাথে মিলিয়ে professional দেখাচ্ছেন।",
    "general": "আপনার industry-তে অনেকে ইতিমধ্যে eBitans-এ এসে এগিয়ে যাচ্ছেন।",
}


def get_fomo_message(business_type: str) -> str:
    bt = normalize_text(business_type or "").lower()
    for key in COMPETITOR_FOMO_MESSAGES:
        if key != "general" and key in bt:
            return COMPETITOR_FOMO_MESSAGES[key]
    return COMPETITOR_FOMO_MESSAGES["general"]


# ── Reciprocity Hook (#44) ────────────────────────────────────────────────────

RECIPROCITY_HOOKS = [
    "আমি আপনার জন্য free-তে business type অনুযায়ী best package suggestion দিচ্ছি — এটা normally পরামর্শ ফি নেওয়া হয়।",
    "আপনার business-এর জন্য কোন add-on গুলো সবচেয়ে useful হবে সেটা বিনামূল্যে বলে দিচ্ছি।",
    "আমি আপনার জন্য specifically relevant demo sites বেছে দিচ্ছি — কোনো extra charge নেই।",
]


def get_reciprocity_hook(session_id: str = "") -> str:
    idx = sum(ord(c) for c in (session_id or "a")) % len(RECIPROCITY_HOOKS)
    return RECIPROCITY_HOOKS[idx]


# ── ROI Calculator (#45) ──────────────────────────────────────────────────────

def calculate_roi_pitch(monthly_orders: int = 50, avg_order_value: int = 500) -> str:
    """Generates a simple ROI pitch based on estimated orders."""
    monthly_revenue = monthly_orders * avg_order_value
    return (
        f"আপনি যদি মাসে {monthly_orders}টা অর্ডার পান (avg {avg_order_value} টাকা) = "
        f"{monthly_revenue:,} টাকা revenue। "
        "eBitans-এর current offer details representative call-এ বুঝিয়ে বললে ROI sideটা clear হবে।"
    )


def build_roi_hint(memory: dict) -> str:
    """ROI pitch hint for objection/price stage."""
    stage = normalize_text(memory.get("sales_stage") or "")
    if stage not in ("objection", "price_discussed"):
        return ""
    return f"[ROI Angle] {calculate_roi_pitch()}"


# ── Objection Pre-emption (#46) ───────────────────────────────────────────────

PREEMPTIVE_OBJECTIONS = {
    "price": "দাম নিয়ে জানতে চাইলে exact amount না বলে current offer details-এর জন্য mobile number ও suitable call time চাইবেন।",
    "technical": "অনেকেই ভাবেন technical knowledge লাগবে — আসলে লাগে না। Admin panel একদম simple, ৩ দিনেই comfortable হয়ে যাবেন।",
    "trust": "Online-এ trust নিয়ে সন্দেহ থাকাটা স্বাভাবিক — আমরা ICT Ministry portfolio company, Trade License আছে।",
    "facebook": "Facebook page তো আছেই — website সেটার replacement না, supplement। Facebook থেকে website-এ traffic আনুন।",
}


def get_preemptive_objection(stage: str, memory: dict) -> str:
    """Pre-empt common objections before customer raises them."""
    if stage == "exploring":
        return PREEMPTIVE_OBJECTIONS.get("technical", "")
    if stage == "qualified":
        return PREEMPTIVE_OBJECTIONS.get("price", "")
    return ""


# ── Annual Plan Free Months Framing (#41) ─────────────────────────────────────

def build_annual_framing_hint(memory: dict) -> str:
    """'X মাস ফ্রি পাচ্ছেন' framing for yearly plans."""
    pkg = normalize_text(memory.get("suggested_package") or "").lower()
    if not pkg:
        return ""

    return (
        f"[Annual Framing] {pkg.title()} yearly option আছে। "
        "Exact amount না বলে current offer details-এর জন্য representative callback offer করুন।"
    )


# ── Price Anchoring (#42) ─────────────────────────────────────────────────────

def build_price_anchoring_hint(memory: dict) -> str:
    """Show Premium first, then bring down to recommended package."""
    pkg = normalize_text(memory.get("suggested_package") or "").lower()
    if pkg in ("premium", "standard plus"):
        return ""
    lines = [
        "[Price Anchoring] Exact price anchoring এখন বন্ধ।",
        f"Recommended package হিসেবে {pkg.title() or 'Standard'} fit হতে পারে বলে explain করুন।",
        "Current offer details জানতে mobile number ও suitable call time চাইবেন।",
    ]
    return "\n".join(lines)


def _pkg_monthly(pkg: str) -> str:
    return ""
