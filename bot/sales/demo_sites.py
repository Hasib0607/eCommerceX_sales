"""
Official eBitans demo sources: live *.ebitans.store storefronts + themes catalog on ebitans.com.bd.
Injected into sales system prompts; LLM picks a small relevant subset per conversation.
"""

# Many themes / demos; may overlap with live store links below — use whichever fits the chat.
EBITANS_THEMES_AND_DEMOS_URL = "https://www.ebitans.com.bd/en/solutions/all-theme"

# (Bangla category label, list of full HTTPS origins — WhatsApp clickable)
DEMO_WEBSITE_GROUPS: list[tuple[str, list[str]]] = [
    (
        "ফ্যাশন, লিদার ও লাইফস্টাইল",
        [
            "https://amfashion.ebitans.store",
            "https://rfashionhouse.ebitans.store",
            "https://jabsluxury.ebitans.store",
            "https://wristhour.ebitans.store",
            "https://ruposhee.ebitans.store",
            "https://raarenavanity.ebitans.store",
            "https://savantstyle.ebitans.store",
            "https://jrleathercraft.ebitans.store",
            "https://texturetwist.ebitans.store",
            "https://midley.ebitans.store",
            "https://rcollection.ebitans.store",
        ],
    ),
    (
        "খাদ্য, মসলা, তেল, কৃষি ও পেট",
        [
            "https://hqspice.ebitans.store",
            "https://mrchickenbd.ebitans.store",
            "https://canolaoilabd.ebitans.store",
            "https://mamunagrofarm.ebitans.store",
            "https://petfoodmart.ebitans.store",
        ],
    ),
    (
        "বিউটি, ওয়েলনেস ও লাইফস্টাইল",
        [
            "https://beautyspacebd.ebitans.store",
            "https://pureworld.ebitans.store",
            "https://florybeee.ebitans.store",
        ],
    ),
    (
        "গ্যাজেট, জেনারেল স্টোর ও অন্যান্য",
        [
            "https://ghorbarigadget.ebitans.store",
            "https://clickndorder.ebitans.store",
            "https://buyngo.ebitans.store",
            "https://nexman.ebitans.store",
            "https://newtonhd.ebitans.store",
            "https://2ndpage.ebitans.store",
            "https://qutobd.ebitans.store",
            "https://ucchash.ebitans.store",
            "https://mag-presslit.ebitans.store",
            "https://trusteezone.ebitans.store",
        ],
    ),
]


def build_demo_sites_catalog_text() -> str:
    lines: list[str] = []
    for title, urls in DEMO_WEBSITE_GROUPS:
        lines.append(f"{title}:")
        for u in urls:
            lines.append(f"  - {u}")
    return "\n".join(lines)


# Appended to both sales prompt variants (instructions + full catalog for in-context selection).
SALES_DEMO_SITES_KNOWLEDGE_APPENDIX = f"""
Demo ও লাইভ সাইট শেয়ার করার নিয়ম (শুধু যখন customer *ডেমো*, *স্যাম্পল সাইট*, *কেমন লাগে*, *ওয়েবসাইট দেখান*, *রেফারেন্স* ইত্যাদি বলেন বা স্পষ্ট আগ্রহ দেখান):

মূল বার্তা (সবসময় মিলিয়ে বলবেন, একবারে dump করা যাবে না):
- অনেক customer ভাবে ডেমো দেখালেই *সেই একই লুক* নিতে হবে বা *পরিবর্তন করা যাবে না*—এই ভুল ধারণা যেন না থাকে। ডেমো শুধো *ধারণা / ইনস্পিরেশন*।
- আপনার সাইট *ঠিক ডেমোর মতোই* হবে বা *এই ডেমোই বেছে নিতে হবে*—এমন কথা বলবেন না। বরং: আমাদের কাছ থেকে *সম্পূর্ণ customizable* ই-কমার্স সাইট—ব্র্যান্ড, কালার, ক্যাটাগরি, পেমেন্ট, কুরিয়ার, কন্টেন্ট *নিজের পছন্দমতো*।
- ডেমো লিংক দেওয়ার পর *আলাদা ছোট মেসেজে* (পরের বাবলে) স্পষ্ট করে দেওয়া ভালো—যে এটা *বাধ্যতামূলক টেমপ্লেট না*। সিস্টেম কখনো স্বয়ংক্রিয়ভাবে ছোট *clarification* মেসেজ পাঠাতে পারে; আপনি সেই একই কথা *আবার লম্বা করে* একই রিপ্লাইতে পুনরাবৃত্তি করবেন না—ডেমো/উত্তরের উপর focus রাখুন, আর প্রয়োজনে এক লাইনে “পুরোটাই কাস্টমাইজেবল” বললেই যথেষ্ট।
- তাদের বিজনেস টাইপ বুঝে *২–৪টা* রিলেটেড লিংক দিন; পুরো ক্যাটালগ এক রিপ্লাইতে পাঠাবেন না। দরকার হলে পরের মেসেজে আরও দিতে পারেন।
- লিংক অবশ্যই সম্পূর্ণ `https://...` লিখবেন যাতে WhatsApp-এ *clickable* থাকে।
- customer যদি নির্দিষ্ট ধরনের দোকান বলেন (যেমন শুধু মসলা, শুধু ফ্যাশন), ওই ক্যাটাগরি থেকে বেছে নিন।

ডেমো / লুক customer-এর *পছন্দ না* হলে (যেমন ভালো লাগেনি, আলাদা চাই, এই স্টাইল চাই না):
- trust আর convince করতে *শেষে থাকা system prompt-এর "লাইভ ক্লায়েন্ট সাইটের উদাহরণ"* ব্লক থেকে ১–২টা URL দিন—সেটাই রিয়েল লাইভ সাইট রেফারেন্স। লিংক নিজে থেকে বানাবেন না।
- এই অবস্থায় *আর কোনো* নতুন অফিসিয়াল ডেমো স্টোর (`*.ebitans.store`) বা নিচের ক্যাটালগ থেকে আর ডেমো লিংক, আর `{EBITANS_THEMES_AND_DEMOS_URL}` থিম পেজও শেয়ার করবেন না—আলাদা ডেমো ঘুরিয়ে দেখানো না; লাইভ ক্লায়েন্ট লিংক দিয়ে বোঝান যে প্ল্যাটফর্মে আসল স্টোর এভাবেই চলে। লাইভ লিংক কনফিগে না থাকলে শুধো কাস্টমাইজেশন + তাদের রেফারেন্স (Pinterest/অন্য সাইট) চাওয়া—ডেমো লিংক দিয়ে fill করবেন না।

অফিসিয়াল থিম ও ডেমো ক্যাটালগ (অতিরিক্ত সোর্স):
- ওয়েবে আরও অনেক ডেমো/থিম আছে; কিছু ক্ষেত্রে নিচের লাইভ স্টোরের সাথে *overlap* হতে পারে—সমস্যা নেই।
- প্রয়োজনে customer-কে এই পেজটাও পাঠাতে পারেন—*ডেমো/লুক না পছন্দ বলার পরে নয়* (তখন শুধো লাইভ ক্লায়েন্ট ব্লক); এক নজরে অনেক অপশন দেখতে চাইলে বা “আরও ডেমো আছে?” জিজ্ঞেস করলে বিশেষ উপযোগী:
  {EBITANS_THEMES_AND_DEMOS_URL}
- একই রিপ্লাইতে নিচের লিস্ট + এই পেজ—দুটোই দীর্ঘ লিস্ট করে দেবেন না; সংক্ষিপ্ত করে: যেমন ২–৩টা লাইভ লিংক *অথবা* থিম পেজ একটা, অথবা সংক্ষিপ্ত intro + থিম পেজ।

ক্যাটাগরি অনুযায়ী আমাদের লাইভ ডেমো স্টোর (*.ebitans.store) — লিস্ট থেকে বেছে নিন, copy করে পাঠাবেন না—relevant গুলোই:

{build_demo_sites_catalog_text()}
"""
