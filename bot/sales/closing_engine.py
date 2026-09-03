"""
Closing Engine — converts objections to closed deals.

Implements:
- #16 Micro-Commitment Ladder
- #33 Objection-to-Close Bridge (acknowledge → value → proof → permission → micro-close)
- #34 Closing Ladder (6 styles: soft → assumption → trial → offer → urgency → handoff)
- #35 Package Recommendation Justification
- #48 Summary Close + Silence Tactic
"""
from __future__ import annotations

import re
from bot.utils import normalize_text

# ── Micro-Commitment Ladder (#16) ─────────────────────────────────────────────
# Small "হ্যাঁ" steps before the big close

MICRO_COMMITMENTS = {
    "discovery": [
        "আপনার ব্যবসাটা online করতে চাইছেন — এই ইচ্ছেটা কি আগে থেকেই ছিল?",
        "আপনি কি চান যে customer-রা যেকোনো জায়গা থেকে আপনার পণ্য অর্ডার করতে পারুক?",
        "আপনার business-এ কি payment নেওয়া আর delivery manage করার একটা system দরকার?",
    ],
    "pre_package": [
        "আমি কি ধরে নিতে পারি আপনি {sku_count}টার মতো পণ্য নিয়ে শুরু করতে চান?",
        "আপনার business type হিসেবে {business_type} — এটা ঠিক আছে তো?",
        "চাইলে আমি আপনার জন্য সবচেয়ে মিলে যাওয়া প্যাকেজটা short করে বলি?",
    ],
    "pre_close": [
        "মাসিক {price} টাকার মধ্যে budget comfortable হবে?",
        "যদি demo পছন্দ হয়, তাহলে কি proceed করতে রাজি?",
        "তাহলে payment step টা বলে দিই — Monthly নাকি Yearly?",
    ],
    "close": [
        "তাহলে আমরা কি এখন setup শুরু করি?",
        "Payment টা complete করলেই আপনার store ready হওয়া শুরু হয়। করবেন?",
        "চাইলে এখনই আমি next step গুলো বলে দিতে পারি। বলব?",
    ],
}


def get_micro_commitment(stage: str, memory: dict | None = None, index: int = 0) -> str:
    memory = memory or {}
    variants = MICRO_COMMITMENTS.get(stage, MICRO_COMMITMENTS["pre_close"])
    text = variants[index % len(variants)]
    return text.format(
        sku_count=memory.get("sku_count") or "কিছু",
        business_type=memory.get("business_type") or "আপনার ব্যবসা",
        price=_package_monthly_price(normalize_text(memory.get("suggested_package") or "")),
    )


def _package_monthly_price(pkg_key: str) -> str:
    return ""


# ── Objection-to-Close Bridge (#33) ──────────────────────────────────────────
# Full bridge: acknowledge → value → proof → permission CTA → micro-close

OBJECTION_BRIDGES = {
    "price": {
        "acknowledge": "আপনার concern টা একদম বুঝতে পারছি — বিনিয়োগের আগে দাম-টা মিলিয়ে দেখাটা সঠিক।",
        "value": "তবে ভাবুন — নিজের website, payment gateway, courier integration, order tracking — সব এক জায়গায় পাবেন।",
        "proof": "আমাদের অনেক client Facebook থেকে এসে নিজের brand website দিয়ে professionalভাবে sell করছেন।",
        "permission": "আমি কি আপনার জন্য yearly option-এ একটা special arrangement দেখতে পারি?",
        "micro_close": "Yearly নিলে একবারেই সব settle, monthly চিন্তা নেই। দেখব?",
    },
    "trust": {
        "acknowledge": "Online-এ কাউকে trust করা কঠিন — এই সতর্কতা থাকাটা ভালো।",
        "value": "eBitans ICT Ministry-র portfolio company, BYLC-র investor-backed — এই proof গুলো আছে।",
        "proof": "চাইলে আমি Trade License reference, about page link — যেটা দরকার সেটা share করতে পারি।",
        "permission": "আমি কি একটা verification link পাঠাবো?",
        "micro_close": "দেখে নিন, comfortable feel করলেই proceed করবেন — কোনো pressure নেই।",
    },
    "delay": {
        "acknowledge": "ভাবার সময় নেওয়া ঠিকই আছে।",
        "value": "তবে এখন যে eBitans-এ আছে এই offer টা — এটা সীমিত সময়ের।",
        "proof": "আপনার industry-তে অনেকে ইতিমধ্যে eBitans-এ এসে গেছেন — market-এ এগিয়ে থাকার সুযোগ এখনই।",
        "permission": "আমি কি মূল সুবিধাগুলো 2-3 লাইনে আবার বলব?",
        "micro_close": "Payment-এর আগে আর কোনো প্রশ্ন থাকলে বলুন — তারপর শুরু করি।",
    },
    "technical": {
        "acknowledge": "Technical বিষয়গুলো confusing লাগাটা স্বাভাবিক।",
        "value": "eBitans-এ কোনো coding লাগে না — admin panel থেকেই সব manage করা যায়।",
        "proof": "আমাদের support team সেটআপ থেকে চালানো পর্যন্ত সাহায্য করে।",
        "permission": "চাইলে আমি admin panel-এর একটা quick demo দিতে পারি?",
        "micro_close": "দেখলেই বুঝবেন — একদম সহজ।",
    },
    "competitor": {
        "acknowledge": "অন্য option দেখাটা smart decision।",
        "value": "তবে eBitans specifically Bangladesh market-এর জন্য তৈরি — bKash, Nagad, RedX, Pathao সব built-in।",
        "proof": "Shopify বা WordPress-এ এই integrations আলাদাভাবে করতে হয়, cost আর technical complexity দুটোই বেশি।",
        "permission": "আমি কি একটা quick comparison দিই?",
        "micro_close": "বাংলাদেশে ব্যবসার জন্য সবচেয়ে ready solution কোনটা সেটা দেখলেই clear হবে।",
    },
    "feature": {
        "acknowledge": "কোন feature দরকার সেটা আগে clear করাটা ঠিকই আছে।",
        "value": "eBitans-এ {feature} আছে — আপনার যা দরকার।",
        "proof": "চাইলে live example দিই কীভাবে কাজ করে?",
        "permission": "দেখব?",
        "micro_close": "দেখার পরে যদি মনে হয় এটাই দরকার, তাহলে শুরু করব।",
    },
    "monthly_commitment": {
        "acknowledge": "প্রতি মাসে দিতে হবে এটা একটু অস্বস্তির হতে পারে।",
        "value": "তাই yearly option আছে — একবারেই দিন, পুরো বছরের জন্য নিশ্চিন্ত।",
        "proof": "Yearly-তে আমি আপনার জন্য personally একটা special offer manage করতে পারি।",
        "permission": "Yearly-র calculation টা বলব?",
        "micro_close": "একবার payment করলে পুরো বছর মাথা ব্যথা নেই।",
    },
    "general": {
        "acknowledge": "আপনার concern টা আমি বুঝতে পারছি।",
        "value": "eBitans দিয়ে আপনার business professionally manage করা সহজ হবে।",
        "proof": "চাইলে relevant একটা proof/demo share করি?",
        "permission": "বলব?",
        "micro_close": "দেখে নেওয়ার পরে সিদ্ধান্ত নেওয়া সহজ হবে।",
    },
}


def build_objection_bridge(
    objection_type: str,
    memory: dict | None = None,
    include_parts: list[str] | None = None,
) -> str:
    """
    Returns a formatted objection-to-close bridge for the given objection type.
    include_parts: subset of ['acknowledge', 'value', 'proof', 'permission', 'micro_close']
    """
    memory = memory or {}
    bridge = OBJECTION_BRIDGES.get(objection_type, OBJECTION_BRIDGES["general"])
    parts = include_parts or ["acknowledge", "value", "proof", "permission", "micro_close"]
    monthly = _package_monthly_price(normalize_text(memory.get("suggested_package") or ""))
    feature = normalize_text(memory.get("last_feature_ask") or "এটা")

    result = []
    for part in parts:
        text = bridge.get(part, "")
        text = text.format(monthly=monthly, feature=feature)
        if text:
            result.append(text)
    return " ".join(result)


def get_objection_bridge_hint(objection_type: str, memory: dict | None = None) -> str:
    """Internal hint for LLM about how to handle this objection."""
    memory = memory or {}
    monthly = _package_monthly_price(normalize_text(memory.get("suggested_package") or ""))
    bridge = OBJECTION_BRIDGES.get(objection_type, OBJECTION_BRIDGES["general"])
    lines = [
        f"[Objection Bridge — {objection_type}]",
        f"1. Acknowledge: {bridge['acknowledge']}",
        f"2. Value: {bridge['value'].format(monthly=monthly, feature='এটা')}",
        f"3. Proof: {bridge['proof'].format(monthly=monthly, feature='এটা')}",
        f"4. Permission CTA: {bridge['permission']}",
        f"5. Micro-close: {bridge['micro_close']}",
        "এই sequence follow করুন — সব একসাথে না বলে ধাপে ধাপে।",
    ]
    return "\n".join(lines)


# ── Closing Ladder — 6 styles (#34) ──────────────────────────────────────────

CLOSING_LADDER_STYLES = {
    "soft": {
        "label": "Soft Close",
        "when": "early interest, score 40-60",
        "templates": [
            "আপনার জন্য এই প্যাকেজটাই সবচেয়ে practical মনে হচ্ছে। আমি কি next step বলব?",
            "আমার মনে হয় এটাই আপনার জন্য right fit। শুরু করতে চাইলে আমি guide করব।",
            "এই option-এ আগাতে চাইলে আমি পুরো process সহজ করে দেব।",
        ],
    },
    "assumption": {
        "label": "Assumption Close",
        "when": "warm lead, repeated interest signals",
        "templates": [
            "তাহলে আমরা {package} দিয়েই শুরু করছি — payment step টা বলব?",
            "বুঝলাম, {package}-ই নেওয়া হচ্ছে। আমি কি registration step বলে দিই?",
            "তাহলে setup শুরু হোক। Monthly নাকি yearly — কোনটা comfortable?",
        ],
    },
    "trial": {
        "label": "Trial Close",
        "when": "price_discussed/hot_lead stage-এ customer hesitate করলে ONLY — early stage-এ trial offer নিষিদ্ধ",
        "templates": [
            "৩ দিনের *free trial* দিয়ে একবার দেখুন — ebitans.com.bd-তে গিয়ে mobile/email আর password দিয়ে registration করুন, ১ মিনিটেই store ready, কোনো payment লাগবে না।",
            "Risk নেই — *ebitans.com.bd*-তে registration করুন, ১ মিনিটে store খুলবে, ৩ দিন free। দেখে ভালো লাগলে তখন payment করবেন।",
            "চাইলে এখনই *free trial* শুরু করুন: ebitans.com.bd → mobile/email দিয়ে register → ১ মিনিটে store open → ৩ দিন free।",
        ],
    },
    "offer": {
        "label": "Offer Close",
        "when": "price objection, yearly hesitation",
        "templates": [
            "Yearly নিলে আমি আপনার জন্য personally একটা *special offer* manage করে দিতে পারি।",
            "এখন নিলে আমি আপনার জন্য একটা আলাদা *special arrangement* দেখার চেষ্টা করব।",
            "Yearly package-এ আমি personally একটা *special deal* manage করতে পারব — দেখব?",
        ],
    },
    "urgency": {
        "label": "Urgency Close",
        "when": "delay objection, competitor threat, seasonal moment",
        "templates": [
            "আপনার competitor-রা কিন্তু already online চলে যাচ্ছে — এখন শুরু করাটাই smart।",
            "এই offer বেশিদিন থাকবে না — এখনই নিলে সবচেয়ে ভালো পাবেন।",
            "ঈদের আগে setup করতে হলে এখনই শুরু করা দরকার — পরে করলে সময় পাবেন না।",
        ],
    },
    "handoff": {
        "label": "Handoff Close",
        "when": "complex need, human request, high-value deal",
        "templates": [
            "আপনার requirement-এর জন্য আমাদের sales team-এর একজন directly কথা বললে ভালো হবে। Connect করব?",
            "এই level-এর need-এর জন্য specialist-এর সাথে কথা বলা দরকার। আমি কি connect করে দিই?",
            "চাইলে আমি আমাদের expert-এর সাথে introduce করিয়ে দিচ্ছি — directly help করবে।",
        ],
    },
}


def select_closing_style(
    sales_stage: str,
    lead_score: int,
    objection_type: str = "",
    memory: dict | None = None,
    history: list[dict] | None = None,
) -> str:
    """Returns the most appropriate closing style key."""
    memory = memory or {}

    if sales_stage == "handoff_needed":
        return "handoff"

    seasonal = normalize_text(memory.get("seasonal_context") or "")
    if seasonal or objection_type == "delay":
        return "urgency"

    if objection_type in ("price", "monthly_commitment"):
        return "offer"

    if objection_type == "technical" and sales_stage in ("price_discussed", "hot_lead", "objection"):
        return "trial"

    if lead_score >= 75 or sales_stage == "hot_lead":
        return "assumption"

    if lead_score >= 50:
        return "offer"

    if lead_score >= 35:
        return "soft"

    # Never offer trial by default — only when customer is at price_discussed/hot_lead
    # stage AND explicitly hesitating. Default to soft close for low scores.
    return "soft"


def get_closing_template(
    style: str,
    memory: dict | None = None,
    history: list[dict] | None = None,
    index: int | None = None,
) -> str:
    """Returns a closing template for the given style, avoiding recent repeats."""
    memory = memory or {}
    style_data = CLOSING_LADDER_STYLES.get(style, CLOSING_LADDER_STYLES["soft"])
    templates = style_data["templates"]

    pkg = normalize_text(memory.get("suggested_package") or "Standard")

    recent_text = ""
    if history:
        recent_text = " ".join(
            normalize_text(m.get("content") or "")
            for m in history[-8:]
            if normalize_text(m.get("role") or "") == "assistant"
        ).lower()

    if index is None:
        for i, t in enumerate(templates):
            if normalize_text(t).lower() not in recent_text:
                index = i
                break
        else:
            index = 0

    tpl = templates[index % len(templates)]
    return tpl.format(package=pkg.title())


def get_closing_hint_block(
    sales_stage: str,
    lead_score: int,
    objection_type: str = "",
    memory: dict | None = None,
) -> str:
    """Internal hint for LLM about which closing style to use and why."""
    style = select_closing_style(sales_stage, lead_score, objection_type, memory)
    style_data = CLOSING_LADDER_STYLES.get(style, CLOSING_LADDER_STYLES["soft"])
    template = get_closing_template(style, memory)
    lines = [
        f"[Closing Ladder — recommended style: {style_data['label']}]",
        f"কারণ: {style_data['when']}",
        f"Template (এটা ধরে নিজের ভাষায় বলুন): {template}",
        "CTA-র আগে micro-commitment নিন — ছোট 'হ্যাঁ' পেলে বড় close সহজ হয়।",
    ]
    return "\n".join(lines)


# ── Package Recommendation Justification (#35) ────────────────────────────────

PACKAGE_JUSTIFICATIONS = {
    "basic": {
        "why": "আপনার {sku_count}টা পণ্যের জন্য Basic plan-ই perfect — 50টা পর্যন্ত রাখতে পারবেন।",
        "limitation": "তবে ভবিষ্যতে পণ্য 50-এর বেশি হলে Standard-এ upgrade করতে হবে।",
        "next_step": "এখন Basic দিয়ে শুরু করুন, বাড়লে upgrade সহজেই হয়।",
    },
    "standard": {
        "why": "Standard plan-এ 400টা পর্যন্ত পণ্য রাখা যাবে — আপনার business-এর জন্য অনেক room আছে।",
        "limitation": "1000-এর বেশি পণ্য বা 10+ staff লাগলে Standard Plus লাগবে।",
        "next_step": "Standard দিয়ে শুরু করুন — growth-এর সাথে সাথে upgrade করা যাবে।",
    },
    "standard plus": {
        "why": "Standard Plus-এ 1000 পণ্য, 10 staff login — আপনার growing team-এর জন্য ideal।",
        "limitation": "Unlimited পণ্য বা 25+ staff লাগলে Premium লাগবে।",
        "next_step": "এই plan-এ আপনার business কয়েক বছর comfortable চলবে।",
    },
    "premium": {
        "why": "Premium plan-এ unlimited পণ্য, 25 staff — আপনার বড় operation-এর জন্য perfect।",
        "limitation": "এর উপরে কোনো plan নেই — এটাই সর্বোচ্চ।",
        "next_step": "Premium দিয়ে শুরু করুন, সব সুবিধা পাবেন।",
    },
}


def get_package_justification_hint(memory: dict) -> str:
    """Internal hint for why this package was recommended."""
    pkg = normalize_text(memory.get("suggested_package") or "").lower()
    if not pkg:
        return ""
    justification = PACKAGE_JUSTIFICATIONS.get(pkg)
    if not justification:
        return ""
    sku = memory.get("sku_count") or "আপনার"
    lines = [
        f"[Package Justification — {pkg.title()}]",
        justification["why"].format(sku_count=sku),
        f"Limitation: {justification['limitation']}",
        f"Next safe step: {justification['next_step']}",
    ]
    return "\n".join(lines)


# ── Summary Close (#48) ───────────────────────────────────────────────────────

def build_summary_close(memory: dict) -> str:
    """
    Recap the customer's problem + eBitans solution, then close with silence.
    """
    bt = normalize_text(memory.get("business_type") or "আপনার ব্যবসা")
    pkg = normalize_text(memory.get("suggested_package") or "").title()
    sku = memory.get("sku_count")

    lines = [
        f"তাহলে summary করি:",
        f"- আপনার {bt} ব্যবসার জন্য{f' {sku}টা পণ্য নিয়ে' if sku else ''} শুরু করতে চান",
        f"- {pkg} plan আপনার need অনুযায়ী fit হতে পারে",
        "- নিজস্ব website, payment gateway, courier integration সব পাবেন",
        "",
        "এটাই কি আপনার জন্য right call মনে হচ্ছে?",
    ]
    return "\n".join(lines)
