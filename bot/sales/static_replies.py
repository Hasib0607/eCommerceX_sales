def detect_sales_static_reply(user_message: str):
    """
    Clean-start sales static replies.

    Normal operation should use LLM + knowledge + memory.
    This file is kept intentionally minimal and is only used as a fallback
    when the API/LLM is unavailable.
    """
    text = (user_message or "").strip().lower()

    if not text:
        return None

    if any(
        item in text
        for item in [
            "what is ebitans",
            "ebitans ki",
            "ebitans কী",
            "ebitans কি",
            "আপনাদের সার্ভিস",
            "apnader service",
            "কি সার্ভিস",
            "কী সার্ভিস",
        ]
    ):
        return (
            "eBitans হলো একটি *AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম*। "
            "এখান থেকে business-এর জন্য professional online store তৈরি করে product, order, customer, payment gateway, courier integration আর design customization manage করা যায়।"
        )

    if any(item in text for item in ["price", "দাম", "package", "প্যাকেজ", "plan", "monthly", "yearly"]):
        return (
            "বর্তমানে আমাদের কিছু offer চলছে। বিস্তারিত জানতে আপনার mobile number এবং কথা বলার suitable time share করলে আমাদের representative call করে package/offer details বুঝিয়ে বলবেন।"
        )

    if any(item in text for item in ["coding", "কোডিং", "code", "কোড"]):
        return "না 🙂 coding জানা লাগে না। Admin panel থেকেই manage করা যাবে।"

    if any(item in text for item in ["category", "ক্যাটাগরি"]):
        return "জি 🙂 এক website-এ অনেকগুলো category আর subcategory রাখা যাবে।"

    if any(
        item in text
        for item in [
            "demo",
            "ডেমো",
            "sample site",
            "স্যাম্পল",
            "website দেখ",
            "ওয়েবসাইট দেখ",
            "দেখাই",
            "example",
            "রেফারেন্স",
        ]
    ):
        return (
            "জি 🙂 লাইভ ডেমো স্টোর আর থিম ক্যাটালগ দুটোই আছে। "
            "এক নজরে থিম/ডেমো: https://www.ebitans.com.bd/en/solutions/all-theme "
            "আপনার বিজনেস টাইপ এক লাইনে বললে সেই অনুযায়ী আরও কয়েকটা লাইভ ডেমো লিংক পাঠিয়ে দেব।"
        )

    return None
