"""
Customer Success & Post-Sale Engine.

Implements:
- #4  Post-Sale Onboarding Flow (first 48h guide after payment)
- #5  Payment Link Handoff (close → payment link → confirm check)
- #10 Post-Sale Customer Success Sequence (Day 7, Day 14, testimonial ask)
- #27 Referral Ask (post-conversion "পরিচিত কেউ আছেন?")
"""
from __future__ import annotations

from bot.utils import normalize_text

# ── Payment Link Handoff (#5) ─────────────────────────────────────────────────

# ── Payment config — update PAYMENT_PORTAL_URL if eBitans has a payment link ──
MERCHANT_NUMBER = "01886515578"
PAYMENT_PORTAL_URL = ""  # Set this to actual URL when available, e.g. "https://pay.ebitans.com/..."

_PAYMENT_METHODS = "bKash / Nagad / Rocket"


def _format_payment_block(package: str = "", amount: str = "") -> str:
    """Build the standard payment instruction block."""
    lines = []
    if amount:
        lines.append(f"*Package:* {package}  |  *Amount:* ৳{amount}")
    if PAYMENT_PORTAL_URL:
        lines.append(f"*Payment link:* {PAYMENT_PORTAL_URL}")
    lines.append(f"*Merchant number:* {MERCHANT_NUMBER}  ({_PAYMENT_METHODS})")
    lines.append("Payment করার পরে *transaction ID* টা পাঠিয়ে দিন — আমি confirm করে account activate করব।")
    return "\n".join(lines)


PAYMENT_HANDOFF_TEMPLATES = [
    "চমৎকার! তাহলে শুরু করি। 🎉\n\n{payment_block}\n\nকোনো সমস্যা হলে এখানেই বলুন।",
    "দারুণ! এগিয়ে যাই। 😊\n\n{payment_block}\n\nপাঠানোর পরে transaction ID দিন, আমি activate করে দেব।",
    "শুরু করা যাক! 🚀\n\n{payment_block}\n\nPayment হলে এখানেই জানান — আমরা setup শুরু করব।",
]


def get_payment_handoff_message(memory: dict, session_id: str = "") -> str:
    """
    Returns a fully formatted, deterministic payment instruction message.
    LLM is NOT involved — this is always exact same structured output.
    """
    pkg = (memory.get("suggested_package") or "").strip()

    payment_block = _format_payment_block(package=pkg, amount="")
    idx = sum(ord(c) for c in (session_id or "a")) % len(PAYMENT_HANDOFF_TEMPLATES)
    return PAYMENT_HANDOFF_TEMPLATES[idx].format(payment_block=payment_block)


PAYMENT_CONFIRM_FOLLOWUP_TEMPLATES = [
    "Payment টা পেয়েছি কি? Transaction ID পাঠালে আমি এখনই check করতে পারব।",
    "একটু confirm করুন — payment হয়ে গেছে? Transaction ID পাঠালেই activate করে দেব।",
    "Payment-এর কোনো সমস্যা হচ্ছে কি? Transaction ID পাঠান, আমি confirm করছি।",
]


def get_payment_confirm_followup(session_id: str = "", attempt: int = 1) -> str:
    idx = (attempt - 1) % len(PAYMENT_CONFIRM_FOLLOWUP_TEMPLATES)
    return PAYMENT_CONFIRM_FOLLOWUP_TEMPLATES[idx]


def build_payment_handoff_hint(memory: dict) -> str:
    """Internal hint for LLM when customer is at hot_lead/close stage."""
    stage = normalize_text(memory.get("sales_stage") or "")
    payment_sent = memory.get("payment_info_sent")

    if stage not in ("hot_lead", "converted") and not memory.get("payment_intent"):
        return ""

    if payment_sent:
        lines = [
            "[Payment Handoff] Payment info ইতিমধ্যে পাঠানো হয়েছে।",
            "করণীয়: transaction ID confirm হয়েছে কিনা check করুন।",
            f"Followup: {get_payment_confirm_followup()}",
        ]
    else:
        lines = [
            "[Payment Handoff] Customer close-এর কাছাকাছি।",
            "করণীয়: payment information পাঠিয়ে দিন।",
            "Merchant number: 01886515578 (bKash/Nagad/Rocket)",
            "Payment পাওয়ার পরে transaction ID চান।",
        ]
    return "\n".join(lines)


# ── Post-Sale Onboarding Flow (#4) ────────────────────────────────────────────

ONBOARDING_STEPS = [
    {
        "step": 1,
        "title": "Account Setup",
        "message": (
            "🎉 আপনার eBitans store activate হয়ে গেছে!\n\n"
            "*প্রথমে যা করবেন:*\n"
            "1. Login করুন → Dashboard দেখুন\n"
            "2. Store name ও logo set করুন\n"
            "3. Contact info ও address add করুন\n\n"
            "কোনো সমস্যা হলে এখানেই জানান।"
        ),
    },
    {
        "step": 2,
        "title": "Product Upload",
        "message": (
            "এবার পণ্য add করার পালা! 📦\n\n"
            "*পণ্য যুক্ত করতে:*\n"
            "Products → Add Product → Image, name, price, category fill করুন\n\n"
            "একসাথে অনেক পণ্য আছে? আমাদের *Product Upload Service* (৳50/পণ্য) নিলে team করে দেবে।\n\n"
            "কতটা পণ্য দিতে চান এখন?"
        ),
    },
    {
        "step": 3,
        "title": "Payment & Courier Setup",
        "message": (
            "Payment gateway আর courier এখন set করুন! 💳\n\n"
            "*Payment:* Settings → Payment → bKash/Nagad/Rocket যোগ করুন\n"
            "*Courier:* Settings → Courier → RedX/Pathao/Steadfast connect করুন\n\n"
            "এই দুটো set হলে customer অর্ডার দিতে পারবে এবং delivery track করা যাবে।\n\n"
            "কোনো সমস্যা? আমি help করব।"
        ),
    },
    {
        "step": 4,
        "title": "Store Launch Check",
        "message": (
            "প্রায় ready! Launch-এর আগে এগুলো check করুন ✅\n\n"
            "☑️ কমপক্ষে 5-10টা পণ্য আছে\n"
            "☑️ Payment method active\n"
            "☑️ Courier connected\n"
            "☑️ Store logo ও info সঠিক\n\n"
            "সব ঠিক থাকলে আপনার store link share করুন — আমি একবার দেখে দেব।"
        ),
    },
]


def get_onboarding_message(step: int) -> str:
    """Returns onboarding message for a given step (1-4)."""
    for s in ONBOARDING_STEPS:
        if s["step"] == step:
            return s["message"]
    return ONBOARDING_STEPS[0]["message"]


def build_onboarding_hint(memory: dict) -> str:
    """Internal hint for LLM when customer just converted."""
    stage = normalize_text(memory.get("sales_stage") or "")
    onboarding_step = int(memory.get("onboarding_step") or 0)

    if stage != "converted":
        return ""

    if onboarding_step == 0:
        return (
            "[Post-Sale Onboarding] Customer সবে convert হয়েছে।\n"
            "করণীয়: onboarding Step 1 পাঠান — account setup guide।\n"
            f"Message: {ONBOARDING_STEPS[0]['message'][:100]}..."
        )
    elif onboarding_step < 4:
        next_step = onboarding_step + 1
        step_data = next((s for s in ONBOARDING_STEPS if s["step"] == next_step), None)
        if step_data:
            return (
                f"[Post-Sale Onboarding] Step {onboarding_step} complete।\n"
                f"করণীয়: Step {next_step} ({step_data['title']}) পাঠান।"
            )
    return "[Post-Sale Onboarding] Onboarding complete। Customer Success check-in এ move করুন।"


# ── Customer Success Sequence (#10) ──────────────────────────────────────────

CUSTOMER_SUCCESS_MESSAGES = {
    "day_7": [
        (
            "{name}ভাইজান, কেমন চলছে store? 🙂 এক সপ্তাহ হয়ে গেল — কোনো সমস্যা হচ্ছে? "
            "পণ্য add করা কি শুরু হয়েছে?"
        ),
        (
            "{name}আপু, store-এর প্রথম সপ্তাহ কেমন গেল? কোনো প্রশ্ন বা সমস্যা থাকলে বলুন। 😊"
        ),
        (
            "১ সপ্তাহ হয়ে গেল! Store কি ঠিকঠাক চলছে? কোনো help লাগলে এখানেই বলুন।"
        ),
    ],
    "day_14": [
        (
            "{name}, ২ সপ্তাহ হয়ে গেছে! 🎉 Store কি ভালো চলছে? "
            "প্রথম order এসেছে? কোনো update থাকলে share করুন!"
        ),
        (
            "২ সপ্তাহের milestone! আপনার store কেমন perform করছে? "
            "কোনো challenge হলে বলুন, আমরা help করব।"
        ),
    ],
    "testimonial_ask": [
        (
            "আপনার experience ভালো হয়েছে শুনে খুশি হলাম! 😊 "
            "চাইলে একটু feedback দিলে আমাদের অনেক help হবে — "
            "video হলে best, না হলে 2-3 লাইন text-ও হবে। দেবেন?"
        ),
        (
            "আপনার success দেখে সত্যিই ভালো লাগছে! আপনার মতো অন্য entrepreneur-দের "
            "inspire করতে কি একটা ছোট testimonial দিতে পারবেন? 🙏"
        ),
        (
            "আপনার experience অন্য business owner-দের কাজে লাগতে পারে। "
            "একটা ছোট review/feedback দিলে অনেক কেউ উপকৃত হবে।"
        ),
    ],
}


def get_customer_success_message(
    stage: str,
    memory: dict,
    session_id: str = "",
) -> str:
    """Returns appropriate customer success message."""
    templates = CUSTOMER_SUCCESS_MESSAGES.get(stage, [])
    if not templates:
        return ""
    idx = sum(ord(c) for c in (session_id or "a")) % len(templates)
    text = templates[idx]

    name = normalize_text(memory.get("customer_name") or "")
    first = name.split()[0] if name else ""
    return text.format(name=first + " " if first else "")


def build_customer_success_hint(memory: dict, days_since_conversion: int = 0) -> str:
    """Internal hint for LLM about customer success check-ins."""
    stage = normalize_text(memory.get("sales_stage") or "")
    if stage != "converted":
        return ""

    if days_since_conversion >= 14:
        check_stage = "testimonial_ask"
        note = "14 দিন হয়েছে — check-in করুন এবং testimonial ask করুন।"
    elif days_since_conversion >= 7:
        check_stage = "day_14"
        note = "14 দিনের check-in করুন।"
    elif days_since_conversion >= 1:
        check_stage = "day_7"
        note = "7 দিনের check-in করুন।"
    else:
        return ""

    msg = get_customer_success_message(check_stage, memory)
    return f"[Customer Success — {check_stage}]\n{note}\nMessage suggestion: {msg[:150]}..."


# ── Referral Ask (#27) ────────────────────────────────────────────────────────

REFERRAL_TEMPLATES = [
    (
        "একটা কথা জিজ্ঞেস করি — আপনার পরিচিত কেউ কি আছেন যারা online business করতে চান? "
        "আমাদের refer করলে তারাও উপকৃত হবে। 🙏"
    ),
    (
        "আপনার মতো আরো কেউ যদি online-এ আসতে চান — তাদের আমাদের সাথে connect করে দিতে পারেন? "
        "আপনার recommendation অনেক কাজে লাগবে। 😊"
    ),
    (
        "আপনি eBitans-এ ভালো করছেন — এটা দেখে পরিচিতদের কেউ interested হতে পারে। "
        "Refer করলে তারাও সুবিধা পাবে।"
    ),
]


def get_referral_ask(session_id: str = "") -> str:
    idx = sum(ord(c) for c in (session_id or "a")) % len(REFERRAL_TEMPLATES)
    return REFERRAL_TEMPLATES[idx]


def should_ask_referral(memory: dict, days_since_conversion: int = 0) -> bool:
    """True when customer is happy (post day 7) and referral not yet asked."""
    stage = normalize_text(memory.get("sales_stage") or "")
    referral_asked = memory.get("referral_asked")
    return (
        stage == "converted"
        and days_since_conversion >= 7
        and not referral_asked
    )
