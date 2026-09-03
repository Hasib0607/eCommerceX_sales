from __future__ import annotations

import re
from functools import lru_cache
from urllib import error as urllib_error
from urllib import request as urllib_request

from bot.utils import normalize_text

SUPPORTED_DOMAIN_TLDS = [".com", ".shop", ".store", ".xyz"]

DOMAIN_AVAILABILITY_PATTERNS = [
    r"\b[a-z0-9][a-z0-9-]{1,62}\.(com|shop|store|xyz)\b.*(?:available|avail|ache|ase|kina|check)",
    r"domain\s*(?:name)?\s*(?:available|avail|free|ache|ase|pabo|pawa jabe)",
    r"domain.*(?:available|avail|free|ache|ase|kina|check)",
    r"ডোমেইন\s*(?:নাম)?\s*(?:available|আছে|পাবো|পাওয়া যাবে|ফ্রি)",
    r"ডোমেইন.*(?:available|আছে|পাবো|পাওয়া যাবে|চেক)",
    r"(?:available|ache|ase)\s*(?:kina)?\s*(?:domain|ডোমেইন)",
    r"(?:available|ache|ase|kina|check).*(?:domain|ডোমেইন)",
    r"domain\s*check",
]

DOMAIN_PRICE_PATTERNS = [
    r"domain\s*(?:price|cost|dame|dam|rate)",
    r"ডোমেইন\s*(?:price|প্রাইস|দাম|রেট|cost)",
    r"\.com\b.*(?:price|dame|dam|দাম|প্রাইস)",
    r"(?:renew|renewal|next year|পরের বছর|next-year).*(?:domain|ডোমেইন|\.com|\.shop|\.store|\.xyz)",
]

DOMAIN_STOPWORDS = {
    "domain", "name", "available", "ache", "ase", "kina", "please", "check",
    "is", "it", "for", "my", "amr", "amar", "ta", "tai", "can", "you",
    "ডোমেইন", "নাম", "আছে", "কিনা", "চেক", "করেন", "করো", "করে", "টা",
}


def looks_like_domain_availability_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in DOMAIN_AVAILABILITY_PATTERNS)


def looks_like_domain_price_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in DOMAIN_PRICE_PATTERNS)


def build_domain_price_reply(user_message: str) -> str:
    return (
        "বর্তমানে domain/package side-এ কিছু offer চলছে। বিস্তারিত জানতে আপনার mobile number "
        "এবং কথা বলার suitable time share করলে আমাদের representative call করে details বুঝিয়ে বলবেন।"
    )


def extract_domain_candidate(user_message: str) -> dict[str, str]:
    text = normalize_text(user_message)
    lowered = text.lower()

    exact_match = re.search(r"\b([a-z0-9][a-z0-9-]{1,62})\.(com|shop|store|xyz)\b", lowered, re.IGNORECASE)
    if exact_match:
        label = exact_match.group(1).strip("-")
        tld = f".{exact_match.group(2).lower()}"
        return {"label": label, "tld": tld, "exact": f"{label}{tld}"}

    latin_chunks = re.findall(r"[a-z0-9][a-z0-9\s-]{2,40}", lowered)
    candidates: list[str] = []
    for chunk in latin_chunks:
        words = [word for word in re.split(r"[\s-]+", chunk) if word and word not in DOMAIN_STOPWORDS]
        if not words:
            continue
        candidate = "".join(words[:3]).strip("-")
        if len(candidate) >= 3:
            candidates.append(candidate[:40])

    if not candidates:
        return {"label": "", "tld": "", "exact": ""}

    label = sorted(candidates, key=len, reverse=True)[0]
    return {"label": label, "tld": "", "exact": ""}


def build_domain_availability_reply(user_message: str) -> str:
    candidate = extract_domain_candidate(user_message)
    label = candidate.get("label") or ""
    exact = candidate.get("exact") or ""
    tld = candidate.get("tld") or ""

    if not label:
        return "জি 🙂 আপনি যে domain name টা check করতে চান সেটা একবার exact করে লিখে দিন, আমি availability দেখে বলছি।"

    exact_to_check = exact or f"{label}.com"
    exact_status = check_domain_availability(exact_to_check)
    suggestions = build_domain_suggestions(label, exact_to_check, preferred_tld=tld)

    if exact_status == "available":
        return (
            f"ভাইজান 🙂 *{exact_to_check}* domain টা available আছে। "
            f"চাইলে এটা দিয়েই এগোনো যাবে। "
            f"আর domain price জানতে চাইলে সেটাও short করে বলে দিচ্ছি।"
        )

    if exact_status == "taken":
        suggestion_line = ""
        if suggestions:
            formatted = ", ".join(f"*{item}*" for item in suggestions[:4])
            suggestion_line = f" তবে related option হিসেবে {formatted} available পেয়েছি।"
        return (
            f"জি 🙂 *{exact_to_check}* domain টা available পাইনি।"
            f"{suggestion_line} "
            f"চাইলে আমি এর মধ্যে কোনটা আপনার brand-এর জন্য বেশি clean হবে সেটাও suggest করতে পারি।"
        )

    if suggestions:
        formatted = ", ".join(f"*{item}*" for item in suggestions[:4])
        return (
            f"আমি *{exact_to_check}* domain টার live availability এখন confirm করতে পারছি না। "
            f"তবে related option হিসেবে {formatted} suggest করা যাচ্ছে। "
            f"চাইলে exact available option confirm করার জন্য আরেকবার domain name টা পাঠান, আমি আবার check করছি।"
        )

    return (
        f"আমি *{exact_to_check}* domain টার availability এই মুহূর্তে confirm করতে পারছি না। "
        f"আপনি চাইলে exact domain name টা আরেকবার পাঠান, আমি আবার check করছি।"
    )


def build_domain_suggestions(label: str, exact_domain: str, preferred_tld: str = "") -> list[str]:
    label = re.sub(r"[^a-z0-9-]", "", label.lower()).strip("-")
    if not label:
        return []

    candidates: list[str] = []

    if preferred_tld != ".com":
        for tld in [".shop", ".store", ".xyz"]:
            candidates.append(f"{label}{tld}")
    else:
        for tld in [".shop", ".store", ".xyz"]:
            candidates.append(f"{label}{tld}")

    for tld in SUPPORTED_DOMAIN_TLDS:
        candidates.append(f"{label}bd{tld}")

    seen = set()
    suggestions: list[str] = []
    for domain in candidates:
        if domain == exact_domain or domain in seen:
            continue
        seen.add(domain)
        if check_domain_availability(domain) == "available":
            suggestions.append(domain)
        if len(suggestions) >= 6:
            break
    return suggestions


@lru_cache(maxsize=512)
def check_domain_availability(domain: str) -> str:
    normalized = normalize_text(domain).lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}\.(com|shop|store|xyz)", normalized):
        return "unknown"

    endpoints = [
        f"https://rdap.org/domain/{normalized}",
        f"https://rdap.verisign.com/com/v1/domain/{normalized}" if normalized.endswith(".com") else "",
        f"https://rdap.identitydigital.services/rdap/domain/{normalized}" if normalized.endswith((".shop", ".store")) else "",
    ]

    headers = {
        "Accept": "application/rdap+json, application/json;q=0.9, */*;q=0.1",
        "User-Agent": "eBitansSalesBot/1.0",
    }

    for endpoint in endpoints:
        if not endpoint:
            continue
        try:
            req = urllib_request.Request(endpoint, headers=headers, method="GET")
            with urllib_request.urlopen(req, timeout=6) as response:
                status_code = int(getattr(response, "status", 200) or 200)
                body = normalize_text(response.read().decode("utf-8", errors="ignore")).lower()
            if status_code == 200:
                return "taken"
            if "not found" in body or "no object found" in body or "domain not found" in body:
                return "available"
            if "ldhname" in body or "object class name" in body:
                return "taken"
        except urllib_error.HTTPError as exc:
            if int(getattr(exc, "code", 0) or 0) == 404:
                return "available"
            try:
                body = normalize_text(exc.read().decode("utf-8", errors="ignore")).lower()
                if "not found" in body or "no object found" in body or "domain not found" in body:
                    return "available"
            except Exception:
                pass
            continue
        except Exception:
            continue

    return "unknown"
