def detect_support_static_reply(user_message: str):
    """
    Clean-start support static replies.

    Keep this minimal. Support should mainly rely on prompt + knowledge.
    Static is only for emergency fallback.
    """
    text = (user_message or "").strip().lower()

    if not text:
        return None

    if any(item in text for item in ["login", "পাসওয়ার্ড", "password", "লগইন"]):
        return "লগইন সমস্যা হলে credential আর password reset option আগে check করুন। দরকার হলে exact error টা বলুন।"

    if any(item in text for item in ["domain", "dns", "ssl", "ডোমেইন"]):
        return "ডোমেইন issue হলে DNS বা nameserver setting আগে check করুন, তারপর propagation এর জন্য কিছু সময় দিন।"

    return None
