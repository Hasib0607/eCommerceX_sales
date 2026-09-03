import re

from bot.sales.lead_intelligence import (
    determine_package_confidence,
    recommend_package_for_context,
    select_close_style,
)
from bot.utils import normalize_text

# ── Win/Loss capture reasons (#31) ────────────────────────────────────────────
WIN_LOSS_REASONS = {
    "win": ["converted", "payment", "start_intent"],
    "loss_price": ["price_too_high", "expensive", "budget"],
    "loss_competitor": ["went_to_competitor", "shopify", "woocommerce", "facebook_only"],
    "loss_not_ready": ["not_ready", "delay", "later"],
    "loss_trust": ["trust_issue", "scam_concern"],
    "loss_silent": ["no_response", "ghosted"],
}


SALES_STAGES = {
    "new",
    "exploring",
    "qualified",
    "package_recommended",
    "price_discussed",
    "objection",
    "hot_lead",
    "handoff_needed",
    "converted",
    "lost",
    "followup",
}


def _has_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


CTA_VARIANTS = {
    "soft_close": [
        "তাহলে এই প্যাকেজ দিয়েই শুরু করলে আপনার জন্য safe হবে। আপনি কি এখন শুরু করতে চাচ্ছেন?",
        "আমার মনে হচ্ছে এই প্যাকেজটাই আপনার জন্য practical start হবে। আমি কি তাহলে next stepটা বলে দিই?",
        "এই optionটা ধরে এগোলে আপনার জন্য ঝামেলা কম হবে। আমি কি শুরু করার processটা বুঝিয়ে দিই?",
        "তাহলে এই প্যাকেজ দিয়েই শুরু করা যায়। আমি কি আপনার জন্য next stepটা সাজিয়ে বলব?",
    ],
    "demo_cta": [
        "চাইলে আমি আপনার business type অনুযায়ী relevant demo দেখাতে পারি। আমি কি share করবো?",
        "আপনার জন্য মিল আছে এমন demo/reference দিলে decision নিতে সহজ হবে। আমি কি পাঠাবো?",
        "চাইলে আমি 1-2টা relevant demo short করে share করতে পারি। দেবো?",
        "আপনি চাইলে আগে demo দেখে নিতে পারেন। আমি কি এখন demo link পাঠাবো?",
    ],
    "live_client_cta": [
        "চাইলে আমি কয়েকটা live client website দেখাতে পারি। আমি কি share করবো?",
        "Real client example দেখলে trust আর idea দুটোই clear হবে। আমি কি link পাঠাবো?",
        "আমি চাইলে আমাদের live client-এর কয়েকটা website link দিতে পারি। দেখবেন?",
        "আপনার confidence-এর জন্য live client reference share করতে পারি। পাঠাবো?",
    ],
    "yearly_offer_cta": [
        "Yearly নিলে আমি আপনার জন্য personally একটা *special offer* manage করে দিতে পারি, শুধু আপনার জন্য। আমি কি yearly optionটা হিসাব করে বলবো?",
        "চাইলে yearly plan-এ আপনার জন্য আলাদা করে একটা *special offer* manage করার চেষ্টা করি। আমি কি সেটা check করবো?",
        "Yearly option নিলে আপনার case ধরে একটু personalized *offer* manage করার সুযোগ থাকে। আমি কি আপনার জন্য দেখে বলবো?",
        "আপনি চাইলে monthly আর yearly দুটো side-by-side short করে বলি, তারপর আপনার জন্য *special offer* sideটাও দেখি। বলবো?",
    ],
    "payment_cta": [
        "আপনি চাইলে আমি payment stepটা একদম short করে বুঝিয়ে দিই। বলবো?",
        "তাহলে চাইলে এখন payment processটা বলে দিতে পারি। আমি কি stepগুলো পাঠাবো?",
        "আপনি ready থাকলে আমি payment method আর next step clear করে দিই। দেবো?",
        "এখন process করতে চাইলে আমি payment instruction short করে দিতে পারি। পাঠাবো?",
    ],
    "human_handoff_cta": [
        "চাইলে আমি sales team-এর একজনকে connect করে দিতে পারি। connect করবো?",
        "এই stage-এ একজন representative কথা বললে decision সহজ হবে। আমি কি connect করে দিই?",
        "আপনি চাইলে আমি একজন sales representative-কে বিষয়টা forward করতে পারি। করবো?",
        "চাইলে human team-এর সাথে কথা বলিয়ে দিতে পারি। এখন connect করবো?",
    ],
    "objection_cta": [
        "চাইলে আমি আপনার concernটা ধরে একদম short করে clear করে বলতে পারি। বলবো?",
        "আপনার doubtটা valid। আমি কি এই pointটা সহজভাবে বুঝিয়ে দিই?",
        "চাইলে আমি এই concern-এর practical sideটা 2-3 লাইনে explain করি। করবো?",
        "আমি কি আপনার এই প্রশ্নটার clear comparison দিয়ে বুঝিয়ে বলি?",
    ],
    "followup_cta": [
        "চাইলে আমি main সুবিধাগুলো short করে আবার সাজিয়ে বলতে পারি। বলবো?",
        "আপনি চাইলে next stepটা সহজ করে 2-3 লাইনে বলে দিই। দেবো?",
        "আমি কি আপনার জন্য এখন সবচেয়ে relevant pointগুলো short করে সাজিয়ে দিই?",
        "চাইলে এখান থেকে কীভাবে এগোবেন সেটা short করে বলে দিচ্ছি। বলবো?",
    ],
    "addon_cta": [
        "আপনার store-এর জন্য আরো কিছু সুবিধা নেওয়ার option আছে। আমি কি relevant একটা-দুটো বলবো?",
        "আমাদের কিছু add-on service আছে যেটা আপনার business-এ কাজে লাগতে পারে। দেখবেন?",
        "Package-এর বাইরেও কিছু extra service আছে আপনার কাজ সহজ করার জন্য। বলবো?",
        "চাইলে আপনার ব্যবসার ধরন অনুযায়ী কোন add-on গুলো লাগতে পারে সেটা suggest করতে পারি। করবো?",
    ],
    "endowment_cta": [
        "আপনার store-এর নামটা কী রাখতে চান? একটু বলুন, আমি আপনার জন্য reserve করে রাখছি।",
        "আপনার জন্য একটা store slot আলাদা করে রাখছি — নামটা কী হবে?",
        "চাইলে এখনই আপনার store নামটা confirm করুন — আমি reserve করে রাখব।",
        "আপনার store-এর নামটা বলুন — এখনই একটু note করে রাখছি আপনার জন্য।",
    ],
    "installment_cta": [
        "বর্তমানে কিছু offer চলছে। বিস্তারিত জানতে mobile number ও suitable time দিলে representative call করে বুঝিয়ে বলবেন।",
        "Package/offer details call-এ clear করে বলা ভালো হবে। আপনার mobile number আর convenient time share করবেন?",
        "Monthly/yearly option আছে। current offer details জানতে representative callback arrange করে দিতে পারি।",
        "আপনার need অনুযায়ী suitable offer জানাতে mobile number ও কথা বলার সময়টা share করবেন?",
    ],
    "decision_maker_cta": [
        "আমি একটা ছোট summary card বানিয়ে দিচ্ছি — বাড়িতে/partner-কে দেখাতে পারবেন। পাঠাবো?",
        "চাইলে আমি সব details একটা ছোট card-এ সাজিয়ে দিই — share করতে পারবেন। দেবো?",
        "আপনার বাড়ির জন্য/partner-এর জন্য একটা simple summary বানিয়ে দিচ্ছি। পাঠাবো?",
    ],
    "win_loss_cta": [
        "আপনি কি এগিয়ে যেতে চান, নাকি আরো কিছু জানতে চান?",
        "এখন কি proceed করতে রাজি? নাকি কোনো আপত্তি আছে?",
        "আপনার মনে এখন কী চলছে বলুন — আমি সাহায্য করব।",
    ],
}


CTA_PERMISSION_MARKERS = [
    "আমি কি",
    "করবো?",
    "করব?",
    "বলবো?",
    "দেবো?",
    "পাঠাবো?",
    "share করবো",
    "connect করবো",
    "শুরু করতে চাচ্ছেন",
    "stepটা",
    "next step",
]

CTA_REPEAT_MARKERS = {
    "soft_close": [
        "শুরু করতে চাচ্ছেন",
        "next stepটা",
        "শুরু করার process",
        "এই প্যাকেজ দিয়েই শুরু",
    ],
    "demo_cta": [
        "relevant demo",
        "demo link",
        "demo/reference",
        "ডেমো",
    ],
    "live_client_cta": [
        "live client",
        "client website",
        "client reference",
        "লাইভ ক্লায়েন্ট",
    ],
    "yearly_offer_cta": [
        "special offer",
        "yearly option",
        "yearly plan",
        "yearly offer",
    ],
    "payment_cta": [
        "payment step",
        "payment process",
        "payment method",
        "payment instruction",
    ],
    "human_handoff_cta": [
        "sales team",
        "representative",
        "human team",
        "connect",
    ],
    "objection_cta": [
        "concernটা",
        "doubtটা",
        "practical side",
        "clear comparison",
    ],
    "followup_cta": [
        "main সুবিধাগুলো",
        "relevant point",
        "কীভাবে এগোবেন",
    ],
    "endowment_cta": [
        "reserve করে রাখছি",
        "store নাম",
        "slot আলাদা",
        "নামটা confirm",
    ],
    "installment_cta": [
        "মাসে মাত্র",
        "monthly.*টাকায়",
        "মাসিক.*টাকা",
        "প্রতিদিনের",
    ],
    "decision_maker_cta": [
        "summary card",
        "বাড়িতে.*দেখাতে",
        "partner.*দেখাবেন",
        "simple summary",
    ],
}


def _looks_like_product_count(text: str) -> bool:
    if not _has_any(text, PRODUCT_COUNT_PATTERNS):
        return False
    has_product_context = _has_any(text, [
        r"product|products|পণ্য|প্রোডাক্ট|sku|item|items",
        r"কয়টা\s*(?:product|products|প্রোডাক্ট|পণ্য|sku)?",
        r"কয়টা\s*(?:product|products|প্রোডাক্ট|পণ্য|sku)?",
        r"কতগুলো\s*(?:product|products|প্রোডাক্ট|পণ্য|sku)?",
        r"koyta\s*(?:product|products|sku)?",
        r"koto\s*(?:product|products|sku)?",
    ])
    has_package_context = _has_any(text, PACKAGE_PATTERNS)
    has_negative_numeric_context = _has_any(text, [
        r"transaction\s*id|tranx\s*id|trx\s*id|txid|reference\s*id|ref\s*(?:id|no|number)",
        r"payment|bkash|nagad|rocket|বিকাশ|নগদ|রকেট|merchant",
        r"(?:^|[\s:])\d{1,6}\s*(?:taka|tk|৳|টাকা)\b",
        r"logo|লোগো",
        r"call|কল|phone|ফোন",
        r"সকাল|দুপুর|বিকাল|সন্ধ্যা|রাত|\bam\b|\bpm\b",
        r"\b\d{1,2}\s*(?:tay|ta|টায়|টার|টা)\s*(?:call|কল|baje|বাজে)?",
        r"\b\d{1,2}\s*(?:baje|বাজে)\b",
    ])
    numbers = [int(item) for item in re.findall(r"\d{1,5}", text)]
    if has_package_context and not has_product_context and numbers and max(numbers) <= 4:
        return False
    if has_negative_numeric_context and not has_product_context:
        return False
    return has_product_context


PRICE_PATTERNS = [
    r"\bprice\b",
    r"\bpricing\b",
    r"\bcost\b",
    r"\bkoto\s*taka\b",
    r"\bprice\s*koto\b",
    r"দাম",
    r"প্রাইস",
    r"কত\s*টাকা",
    r"খরচ",
    r"চার্জ",
]

PRODUCT_COUNT_PATTERNS = [
    r"\b\d{1,5}\s*(?:-|–|—|to|theke|থেকে)\s*\d{1,5}\s*(?:ta|টা|টি|product|products|পণ্য)?",
    r"\b\d{1,5}\s*(?:ta|টা|টি)\s*(?:product|products|পণ্য|প্রোডাক্ট|item|items|sku)\b",
    r"\b\d{1,5}\s*(?:product|products|পণ্য|items?|sku)\b",
    r"(?:product|products|পণ্য|sku).*(?:কত|koyta|koto|হবে|ache|আছে|থাকবে)",
    r"(?:কত|কয়|কয়|koyta|koto)\s*(?:product|products|পণ্য|sku)",
    r"\b(?:প্রায়|প্রায়|around|about)\s*\d{1,5}\s*(?:টা|টি|ta)?\s*(?:product|products|পণ্য|প্রোডাক্ট|sku)\b",
]

PACKAGE_PATTERNS = [
    r"\bpackage\b",
    r"\bplan\b",
    r"প্যাকেজ",
    r"প্ল্যান",
    r"\bbasic\b",
    r"\bstandard(?:\s*plus)?\b",
    r"\bpremium\b",
    r"বেসিক",
    r"স্ট্যান্ডার্ড",
    r"প্রিমিয়াম|প্রিমিয়াম",
]

RENEWAL_PATTERNS = [
    r"\bmonthly\b",
    r"\bmasik\b",
    r"\byearly\b",
    r"\byearly\b",
    r"\bbochor\b",
    r"\bbosor\b",
    r"\bannual\b",
    r"\bekbare\b",
    r"\bone\s*time\b",
    r"\bproti\s*mase\b",
    r"\bprottek\s*mase\b",
    r"\bmas[eay]\s*(?:taka|payment|renew)\b",
    r"মাসিক",
    r"প্রতি\s*মাস",
    r"প্রত্যেক\s*মাস",
    r"বার্ষিক",
    r"বাৎসরিক",
    r"একবারে",
    r"রিনিউ|renew",
]

PAYMENT_PATTERNS = [
    r"\bpayment\b",
    r"\bpay\b",
    r"\bbkash\b",
    r"\bnagad\b",
    r"\brocket\b",
    r"\bssl\b",
    r"\bmerchant\b",
    r"পেমেন্ট",
    r"বিকাশ",
    r"নগদ",
    r"রকেট",
    r"টাকা\s*(?:দিব|দেব|পাঠাব|পেমেন্ট)",
    r"(?:number|নাম্বার|নম্বর)\s*(?:den|দেন|দিন)",
    r"কোথায়\s*টাকা",
    r"kothay\s*taka",
]

START_INTENT_PATTERNS = [
    r"\bnibo\b",
    r"\bnite\s*chai\b",
    r"\bnebo\b",
    r"\bstart\s*(?:korbo|korte|koren|করবো|করতে|করেন)?\b",
    r"\bprocess\b",
    r"\bregistration\b",
    r"\bsign\s*up\b",
    r"নিবো",
    r"নেবো",
    r"নিতে\s*চাই",
    r"শুরু\s*(?:করবো|করতে|করেন|করা)",
    r"সেটআপ\s*(?:করেন|করতে|করে\s*দিন)",
    r"রেজিস্ট্রেশন",
    r"কীভাবে\s*নেব",
    r"কিভাবে\s*নেব",
]

DEMO_PATTERNS = [
    r"\bdemo\b",
    r"\bsample\b",
    r"\bexample\b",
    r"\btheme\b",
    r"\bpreview\b",
    r"ডেমো",
    r"স্যাম্পল",
    r"উদাহরণ",
    r"থিম",
    r"দেখতে\s*চাই",
    r"দেখান",
    r"দেখাবেন",
]

TRUST_PROOF_PATTERNS = [
    r"live\s*client",
    r"real\s*(?:client|website|example)",
    r"client.*(?:website|site|link)",
    r"customer.*(?:website|site|link)",
    r"apnader.*kaj",
    r"already.*kaj",
    r"লাইভ\s*ক্লায়েন্ট",
    r"লাইভ\s*client",
    r"ক্লায়েন্ট.*(?:ওয়েবসাইট|ওয়েবসাইট|লিংক)",
    r"কাস্টমার.*(?:ওয়েবসাইট|ওয়েবসাইট|লিংক)",
    r"আগে.*কাজ",
    r"ভরসা",
    r"বিশ্বাস",
]

SERVICE_INFO_PATTERNS = [
    r"\bservice\b",
    r"\bfeature\b",
    r"\bwhat\s+is\s+e?bitans\b",
    r"\be?bitans\s+(?:ki|what)\b",
    r"সার্ভিস",
    r"ফিচার",
    r"কি\s*কি\s*দেন",
    r"কী\s*কী\s*দেন",
    r"আপনারা\s*কি\s*করেন",
    r"e?bitans.*(?:কি|কী)",
    r"\bcan\s+i\s+(?:get|have)\s+(?:some\s+)?more\s+(?:info|information)(?:\s+on\s+this)?\b",
    r"\b(?:tell|share)\s+me\s+more(?:\s+about\s+this)?\b",
    r"\bmore\s+(?:info|information|details)\b",
    r"(?:আরও|আরো)\s+(?:তথ্য|বিস্তারিত)",
]

HUMAN_CONTACT_PATTERNS = [
    r"\bcall\b",
    r"\bphone\b",
    r"\bhuman\b",
    r"\brepresentative\b",
    r"\bsales\s*team\b",
    r"\boffice\b",
    r"\bvisit\b",
    r"কল",
    r"ফোন",
    r"মানুষ",
    r"প্রতিনিধি",
    r"সেলস\s*টিম",
    r"অফিস",
    r"দেখা\s*কর",
    r"কথা\s*বল",
]

PRICE_OBJECTION_PATTERNS = [
    r"দাম\s*বেশি",
    r"\bbeshi\b",
    r"\bexpensive\b",
    r"\bcostly\b",
    r"কম\s*(?:করেন|হবে|দেন|রাখেন|নেন)",
    r"কমিয়ে\s*দেন",
    r"কমান",
    r"\bdiscount\b",
    r"ডিসকাউন্ট",
    r"অফার",
    r"last\s*price",
    r"best\s*price",
]

TRUST_OBJECTION_PATTERNS = [
    r"\btrust\b",
    r"\bfake\b",
    r"\bscam\b",
    r"\bfraud\b",
    r"ভরসা",
    r"বিশ্বাস",
    r"ফেক",
    r"স্ক্যাম",
    r"প্রমাণ",
]

DELAY_OBJECTION_PATTERNS = [
    r"পরে\s*(?:নেব|নিব|জানাব|বলব)",
    r"\blater\b",
    r"\bpore\s*(?:nibo|nebo|janabo|bolbo)?\b",
    r"\bdekhi\b",
    r"ভাবি",
    r"চিন্তা",
    r"দেখি",
    r"এখন\s*না",
]

TECHNICAL_OBJECTION_PATTERNS = [
    r"বুঝি\s*না",
    r"পারব\s*না",
    r"\btechnical\b",
    r"টেকনিক্যাল",
    r"কোড",
    r"\bcoding\b",
    r"manage\s*করতে\s*পারব",
    r"ঝামেলা",
]

COMPETITOR_OBJECTION_PATTERNS = [
    r"অন্য\s*জায়গায়",
    r"আরেক\s*জায়গায়",
    r"কমে\s*পাচ্ছি",
    r"\bcheap\b",
    r"\bwordpress\b",
    r"\bshopify\b",
    r"\bfacebook\s*page\b",
    r"ফেসবুক\s*পেজ",
    r"ওয়ার্ডপ্রেস|ওয়ার্ডপ্রেস",
]

FEATURE_OBJECTION_PATTERNS = [
    r"এটা\s*(?:হবে|করা\s*যাবে|আছে)\s*(?:না|কি)",
    r"পারবেন\s*না",
    r"লাগবে\s*(?:না|কি)",
    r"custom",
    r"কাস্টম",
    r"design",
    r"ডিজাইন",
    r"payment\s*gateway",
    r"courier",
    r"কুরিয়ার",
]

MONTHLY_COMMITMENT_OBJECTION_PATTERNS = [
    r"প্রতি\s*মাসে\s*দিতে\s*হবে",
    r"প্রত্যেক\s*মাসে\s*টাকা",
    r"proti\s*mase\s*taka",
    r"prottek\s*mase\s*taka",
    r"mase\s*mase\s*taka",
    r"masik.*(?:problem|issue|beshi|jhame?la)",
    r"monthly.*(?:problem|issue|beshi)",
    r"মাসিক.*(?:ঝামেলা|সমস্যা|বেশি)",
    r"একবারে.*(?:নেওয়া|নিতে)",
]

ADDON_INTENT_PATTERNS = [
    r"add.?on",
    r"extra\s*(?:কিছু|সার্ভিস|service|feature|ফিচার)",
    r"আর\s*কী\s*(?:কী|কি)\s*(?:আছে|পাওয়া যায়|সার্ভিস)",
    r"অতিরিক্ত\s*(?:সার্ভিস|ফিচার|service)",
    r"(?:logo|লোগো)\s*(?:design|ডিজাইন|বানানো|করা)",
    r"(?:product|প্রোডাক্ট)\s*(?:upload|আপলোড)\s*(?:করে দেবে|করবে|service)",
    r"(?:sms|এসএমএস)\s*(?:pack|প্যাক|send|পাঠানো)",
    r"(?:pos|পয়েন্ট অব সেল|point of sale)",
    r"(?:booking|বুকিং)\s*(?:system|সিস্টেম)",
    r"(?:affiliate|অ্যাফিলিয়েট)",
    r"(?:android|অ্যান্ড্রয়েড)\s*(?:app|অ্যাপ)",
    r"(?:mobile|মোবাইল)\s*(?:app|অ্যাপ)",
    r"(?:advance|অগ্রিম)\s*(?:payment|পেমেন্ট|টাকা)",
    r"(?:landing|ল্যান্ডিং)\s*(?:page|পেজ)",
    r"(?:activity|অ্যাক্টিভিটি)\s*(?:log|লগ)",
    r"ready\s*to\s*sell",
    r"design\s*(?:package|প্যাকেজ|করে দেবে)",
    r"(?:custom|কাস্টম)\s*(?:logo|লোগো|design|ডিজাইন)",
    r"আলাদা\s*(?:কোনো|কোন|কিছু)\s*(?:সার্ভিস|service|সুবিধা)",
    r"premium\s*domain",
    r"(?:domain|ডোমেইন)\s*(?:কিনতে|নিতে|লাগবে)",
]


def detect_sales_intent(user_message: str, bot_reply: str = "") -> dict:
    text = normalize_text(user_message).lower()
    reply = normalize_text(bot_reply).lower()
    intents: set[str] = set()
    objection = ""

    if _has_any(text, PRICE_PATTERNS):
        intents.add("price")
    if _looks_like_product_count(text):
        intents.add("product_count")
    if _has_any(text, PACKAGE_PATTERNS):
        intents.add("package")
    if _has_any(text, RENEWAL_PATTERNS):
        intents.add("renewal")
    if _has_any(text, PAYMENT_PATTERNS):
        intents.add("payment")
    if _has_any(text, START_INTENT_PATTERNS):
        intents.add("start_intent")
    if _has_any(text, DEMO_PATTERNS):
        intents.add("demo")
    if _has_any(text, TRUST_PROOF_PATTERNS):
        intents.add("trust_proof")
        intents.add("demo")
    if _has_any(text, SERVICE_INFO_PATTERNS):
        intents.add("service_info")
    if _has_any(text, HUMAN_CONTACT_PATTERNS):
        intents.add("human_contact")

    if _has_any(text, PRICE_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "price"
    elif _has_any(text, TRUST_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "trust"
    elif _has_any(text, DELAY_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "delay"
    elif _has_any(text, TECHNICAL_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "technical"
    elif _has_any(text, COMPETITOR_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "competitor"
    elif _has_any(text, FEATURE_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "feature"
    elif _has_any(text, MONTHLY_COMMITMENT_OBJECTION_PATTERNS):
        intents.add("objection")
        objection = "monthly_commitment"

    if _has_any(text, ADDON_INTENT_PATTERNS):
        intents.add("addon_inquiry")

    if objection == "delay":
        intents.discard("start_intent")

    if "প্যাকেজ" in reply or "package" in reply:
        intents.add("package_replied")
    if "মাসিক" in reply or "বার্ষিক" in reply or "price" in reply:
        intents.add("pricing_replied")
    if "demo" in reply or "ডেমো" in reply:
        intents.add("demo_replied")

    primary_order = [
        "payment",
        "start_intent",
        "human_contact",
        "addon_inquiry",
        "objection",
        "renewal",
        "price",
        "package",
        "product_count",
        "trust_proof",
        "demo",
        "service_info",
    ]
    primary = next((item for item in primary_order if item in intents), "general")
    return {
        "primary_intent": primary,
        "intents": sorted(intents),
        "objection": objection,
    }


def calculate_lead_score(existing: dict, intent_info: dict, memory: dict) -> int:
    score = int(existing.get("lead_score") or 0)
    intents = set(intent_info.get("intents") or [])
    previous_intent = normalize_text(existing.get("last_intent") or "")
    primary_intent = normalize_text(intent_info.get("primary_intent") or "")

    weights = {
        "price": 20,
        "product_count": 15,
        "package": 20,
        "renewal": 25,
        "payment": 40,
        "start_intent": 40,
        "human_contact": 30,
        "demo": 10,
        "trust_proof": 15,
        "service_info": 8,
        "objection": 10,
    }
    for intent, points in weights.items():
        if intent in intents:
            score += points

    if primary_intent and primary_intent == previous_intent and primary_intent != "general":
        score += 5
    if memory.get("business_type") and memory.get("sku_count"):
        score += 10
    if memory.get("suggested_package"):
        score += 10
    if memory.get("pricing_sent"):
        score += 8
    if memory.get("payment_intent"):
        score += 20

    return max(0, min(100, score))


def resolve_sales_stage(existing: dict, intent_info: dict, memory: dict, lead_score: int) -> str:
    previous = normalize_text(existing.get("sales_stage") or "")
    if previous in {"converted", "lost"}:
        return previous

    intents = set(intent_info.get("intents") or [])
    if "payment" in intents or "start_intent" in intents or lead_score >= 80:
        return "hot_lead"
    if "human_contact" in intents:
        return "handoff_needed"
    if "objection" in intents:
        return "objection"
    if memory.get("pricing_sent") or "pricing_replied" in intents:
        return "price_discussed"
    if memory.get("suggested_package") or "package_replied" in intents:
        return "package_recommended"
    if memory.get("business_type") or memory.get("sku_count"):
        return "qualified"
    if intents & {"service_info", "demo", "price", "package", "renewal"}:
        return "exploring"
    return previous if previous in SALES_STAGES else "new"


def lead_temperature(lead_score: int, sales_stage: str) -> str:
    if sales_stage in {"hot_lead", "handoff_needed"} or lead_score >= 75:
        return "hot"
    if lead_score >= 40:
        return "warm"
    return "cold"


def next_best_action(sales_stage: str, intent_info: dict, memory: dict) -> str:
    intents = set(intent_info.get("intents") or [])
    if sales_stage == "hot_lead":
        return "payment_or_sales_handoff"
    if sales_stage == "handoff_needed":
        return "connect_human_closer"
    if sales_stage == "objection":
        objection = intent_info.get("objection") or "general"
        return f"handle_{objection}_objection"
    if "trust_proof" in intents:
        return "share_live_client_proof"
    if "demo" in intents:
        return "share_relevant_demo_or_live_client"
    if sales_stage == "price_discussed":
        return "push_yearly_offer_or_payment_step"
    if sales_stage == "package_recommended":
        return "explain_package_value_then_soft_close"
    if not memory.get("sku_count"):
        return "ask_product_count"
    return "continue_need_discovery"


def _cta_type_for_state(memory: dict, intent_info: dict | None = None) -> str:
    memory = memory or {}
    intent_info = intent_info or {}
    intents = {
        item.strip()
        for item in (intent_info.get("intents") or normalize_text(memory.get("intent_signals") or "").split(","))
        if item and item.strip()
    }
    stage = normalize_text(memory.get("sales_stage") or "")
    next_action = normalize_text(memory.get("next_best_action") or "")
    score = int(memory.get("lead_score") or 0)
    objection = normalize_text(memory.get("last_objection") or "")

    if "addon_inquiry" in intents:
        return "addon_cta"

    if stage == "handoff_needed" or next_action == "connect_human_closer":
        return "human_handoff_cta"
    if stage == "hot_lead" or next_action == "payment_or_sales_handoff":
        return "payment_cta"

    # Decision maker detected — offer shareable summary card
    if memory.get("decision_maker_issue"):
        return "decision_maker_cta"

    if stage == "objection" or next_action.startswith("handle_"):
        # Price/monthly objection → installment framing
        if objection in ("price", "monthly_commitment"):
            return "installment_cta"
        return "objection_cta"

    if next_action == "share_live_client_proof" or "trust_proof" in intents:
        return "live_client_cta"
    if next_action == "share_relevant_demo_or_live_client" or "demo" in intents:
        return "demo_cta"
    if stage == "price_discussed" or next_action == "push_yearly_offer_or_payment_step":
        return "yearly_offer_cta"
    if stage == "package_recommended" or next_action == "explain_package_value_then_soft_close":
        return "soft_close"

    # Proactively suggest add-ons only after conversion (paid client)
    if stage == "converted" and memory.get("suggested_package") and not memory.get("addon_suggested"):
        return "addon_cta"

    # Endowment effect: early exploring with no name captured yet
    if stage in ("exploring", "qualified") and not memory.get("store_name_asked") and score >= 20:
        return "endowment_cta"

    if score >= 55 and memory.get("suggested_package"):
        return "soft_close"
    return ""

def _reply_already_has_cta(reply_text: str) -> bool:
    text = normalize_text(reply_text)
    if not text:
        return False
    lowered = text.lower()
    return any(marker.lower() in lowered for marker in CTA_PERMISSION_MARKERS)


def _reply_already_has_question(reply_text: str) -> bool:
    text = normalize_text(reply_text)
    if not text:
        return False
    lowered = text.lower()
    return any(marker in lowered for marker in ["?", "？", "কি ", "কী ", "কিনা", "চান", "বলবেন", "বলুন"])


def _recently_used_cta_type(history: list[dict], cta_type: str, limit: int = 8) -> bool:
    if not cta_type:
        return False
    markers = CTA_REPEAT_MARKERS.get(cta_type, [])
    variants = CTA_VARIANTS.get(cta_type, [])
    recent_assistant = [
        normalize_text(item.get("content") or "")
        for item in (history or [])[-limit:]
        if normalize_text(item.get("role") or "").lower() == "assistant"
    ]
    for message in recent_assistant:
        lowered = message.lower()
        if any(marker.lower() in lowered for marker in markers):
            return True
        if any(normalize_text(variant) == message or normalize_text(variant) in message for variant in variants):
            return True
    return False


def _conversation_recently_had_any_cta(history: list[dict], limit: int = 4) -> bool:
    recent_assistant = [
        normalize_text(item.get("content") or "")
        for item in (history or [])[-limit:]
        if normalize_text(item.get("role") or "").lower() == "assistant"
    ]
    return any(_reply_already_has_cta(message) for message in recent_assistant)


_MONTHLY_PRICES = {
    "basic": "849",
    "standard": "1,490",
    "standard plus": "2,500",
    "premium": "3,990",
}

_CLEAR_COMMITMENT_PATTERNS = [
    r"\b(?:nibo|nebo|nib|niye\s*nibo)\b",
    r"(?:নেব|নিব|নিতে চাই|নিতে চাচ্ছি)",
    r"(?:start|shuru|শুরু).*(?:korbo|korte chai|করব|করবো|করতে চাই)",
    r"(?:payment|পেমেন্ট).*(?:korbo|korte chai|dibo|দিব|দেব|করব|করবো|করতে চাই|দিতে চাই)",
    r"(?:bkash|nagad|rocket|বিকাশ|নগদ|রকেট).*(?:number|নাম্বার|den|din|দেন|দিন)",
    r"(?:final|confirm|ফাইনাল|কনফার্ম).*(?:korun|kori|করুন|করি|hobe|হবে)",
    r"(?:ei|এই).*(?:package|প্যাকেজ|plan|প্ল্যান).*(?:nibo|nebo|নেব|নিব|confirm|কনফার্ম)",
    r"(?:ready|রেডি).*(?:payment|পেমেন্ট|start|শুরু)",
]


def _has_clear_commitment_signal(user_message: str) -> bool:
    text = normalize_text(user_message or "").lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in _CLEAR_COMMITMENT_PATTERNS)


def _pick_cta_variant(cta_type: str, session_id: str, history: list[dict], memory: dict | None = None) -> str:
    variants = CTA_VARIANTS.get(cta_type, [])
    if not variants:
        return ""
    recent_text = "\n".join(
        normalize_text(item.get("content") or "")
        for item in (history or [])[-12:]
        if normalize_text(item.get("role") or "").lower() == "assistant"
    )
    seed = len(history or []) + sum(ord(ch) for ch in normalize_text(session_id + cta_type))
    for offset in range(len(variants)):
        candidate = variants[(seed + offset) % len(variants)]
        if normalize_text(candidate) not in recent_text:
            # Format installment placeholders
            if "{monthly}" in candidate:
                pkg = normalize_text((memory or {}).get("suggested_package") or "basic").lower()
                monthly = _MONTHLY_PRICES.get(pkg, "849")
                candidate = candidate.format(monthly=monthly)
            return candidate
    fallback = variants[seed % len(variants)]
    if "{monthly}" in fallback:
        pkg = normalize_text((memory or {}).get("suggested_package") or "basic").lower()
        fallback = fallback.format(monthly=_MONTHLY_PRICES.get(pkg, "849"))
    return fallback


def maybe_append_sales_cta(
    bot_reply: str,
    memory: dict,
    history: list[dict],
    session_id: str = "",
    intent_info: dict | None = None,
    user_message: str = "",
) -> tuple[str, str]:
    if not bot_reply or not memory:
        return bot_reply, ""
    if _reply_already_has_cta(bot_reply):
        return bot_reply, ""
    if _reply_already_has_question(bot_reply):
        return bot_reply, ""

    cta_type = _cta_type_for_state(memory, intent_info=intent_info)
    if not cta_type:
        return bot_reply, ""
    current_intent = detect_sales_intent(user_message)
    current_intents = set(current_intent.get("intents") or [])
    if "service_info" in current_intents:
        return bot_reply, ""
    if cta_type in {"yearly_offer_cta", "soft_close", "installment_cta"} and not (
        current_intents & {"price", "package", "renewal", "start_intent", "payment"}
    ):
        return bot_reply, ""
    if cta_type == "payment_cta" and not _has_clear_commitment_signal(user_message):
        return bot_reply, ""
    if _conversation_recently_had_any_cta(history):
        return bot_reply, ""
    if _recently_used_cta_type(history, cta_type):
        return bot_reply, ""

    cta = _pick_cta_variant(cta_type, session_id, history, memory=memory)
    if not cta:
        return bot_reply, ""

    separator = "\n\n" if len(normalize_text(bot_reply)) > 90 else " "
    return f"{bot_reply.rstrip()}{separator}{cta}", cta_type


def classify_win_loss(intent_info: dict, memory: dict) -> str:
    """
    Classify deal outcome for win/loss capture (#31).
    Returns: 'win', 'loss_price', 'loss_competitor', 'loss_not_ready',
             'loss_trust', 'loss_silent', or ''
    """
    stage = normalize_text(memory.get("sales_stage") or "")
    if stage == "converted":
        return "win"
    if stage == "lost":
        objection = normalize_text(memory.get("last_objection") or "")
        if objection == "price":
            return "loss_price"
        if objection == "competitor":
            return "loss_competitor"
        if objection == "trust":
            return "loss_trust"
        if objection == "delay":
            return "loss_not_ready"
        return "loss_silent"
    return ""


def enrich_sales_conversion(existing: dict, memory: dict, user_message: str, bot_reply: str) -> dict:
    existing = existing or {}
    memory = memory or {}
    intent_info = detect_sales_intent(user_message, bot_reply)
    score = calculate_lead_score(existing, intent_info, memory)
    stage = resolve_sales_stage(existing, intent_info, memory, score)
    suggested_package = recommend_package_for_context(
        memory,
        existing_package=memory.get("suggested_package") or existing.get("suggested_package") or "",
    )
    package_confidence = determine_package_confidence(memory, suggested_package)
    recommended_close_style = select_close_style(
        sales_stage=stage,
        primary_intent=intent_info["primary_intent"],
        objection_type=intent_info.get("objection") or existing.get("last_objection", ""),
        suggested_package=suggested_package,
        lead_score=score,
        memory=memory,
    )
    next_action = next_best_action(stage, intent_info, {**memory, "suggested_package": suggested_package})

    # Decision maker issue detection (#6)
    from bot.sales.discovery_engine import detect_decision_maker_issue
    decision_maker_issue = detect_decision_maker_issue(user_message)

    # Win/Loss classification (#31)
    combined_memory = {**memory, "sales_stage": stage}
    win_loss = classify_win_loss(intent_info, combined_memory)

    result = {
        "sales_stage": stage,
        "lead_score": score,
        "lead_temperature": lead_temperature(score, stage),
        "last_intent": intent_info["primary_intent"],
        "last_objection": intent_info.get("objection") or existing.get("last_objection", ""),
        "next_best_action": next_action,
        "recommended_close_style": recommended_close_style,
        "suggested_package": suggested_package or existing.get("suggested_package", ""),
        "package_confidence": package_confidence,
        "intent_signals": ",".join(intent_info.get("intents") or []),
    }
    if decision_maker_issue:
        result["decision_maker_issue"] = True
    if win_loss:
        result["win_loss_classification"] = win_loss
    return result
