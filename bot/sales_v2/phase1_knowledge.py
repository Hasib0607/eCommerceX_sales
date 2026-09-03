from __future__ import annotations

from dataclasses import dataclass

from bot.sales.demo_sites import DEMO_WEBSITE_GROUPS, EBITANS_THEMES_AND_DEMOS_URL


@dataclass(frozen=True)
class PackageInfo:
    key: str
    label: str
    monthly: int
    yearly: int
    product_limit: int | None
    reason: str


PACKAGES: tuple[PackageInfo, ...] = (
    PackageInfo("basic", "Basic", 849, 10188, 50, "৫০টা পর্যন্ত product হলে entry-level setup-এর জন্য যথেষ্ট।"),
    PackageInfo("standard", "Standard", 1490, 17880, 400, "৪০০টা পর্যন্ত product নিয়ে regular online store চালাতে practical।"),
    PackageInfo("standard_plus", "Standard Plus", 2500, 30000, 1000, "বেশি product/category থাকলে performance ও capacity-wise safer।"),
    PackageInfo("premium", "Premium", 3990, 47880, None, "large catalog বা unlimited scale-এর জন্য best fit।"),
)


SERVICE_DESCRIPTION_VARIANTS = (
    (
        "eBitans-এ custom এবং theme-based eCommerce website development service দিয়ে থাকি। "
        "আপনার ব্যবসার প্রয়োজন অনুযায়ী monthly বা yearly subscription plan রয়েছে। "
        "এছাড়া চাইলে এককালীন payment-এর মাধ্যমেও নিজস্ব eCommerce website তৈরি করে নিতে পারবেন।"
    ),
    (
        "আমরা eBitans-এ custom ও theme-based eCommerce website development service দিই। "
        "Business need অনুযায়ী monthly/yearly subscription plan আছে। "
        "আর চাইলে one-time payment দিয়েও আপনার নিজস্ব eCommerce website তৈরি করা যাবে।"
    ),
    (
        "eBitans থেকে custom বা theme-based eCommerce website তৈরি করে নেওয়া যায়। "
        "আপনার প্রয়োজন অনুযায়ী monthly বা yearly subscription plan থাকে। "
        "এছাড়া এককালীন payment option-ও আছে, যদি নিজস্ব website একবারে তৈরি করতে চান।"
    ),
)

SERVICE_POINTS = SERVICE_DESCRIPTION_VARIANTS


def recommend_package(sku_count: int | None) -> PackageInfo | None:
    if sku_count is None:
        return None
    for package in PACKAGES:
        if package.product_limit is None or sku_count <= package.product_limit:
            return package
    return PACKAGES[-1]


def package_summary_lines() -> list[str]:
    return [
        f"- {package.label}: "
        + (f"{package.product_limit} product পর্যন্ত" if package.product_limit else "unlimited product")
        for package in PACKAGES
    ]


def select_demo_links(business_type: str = "", limit: int = 3) -> list[str]:
    normalized = (business_type or "").lower()
    preferred_group = None
    if any(word in normalized for word in ("fashion", "clothing", "boutique")):
        preferred_group = "ফ্যাশন"
    elif any(word in normalized for word in ("food", "spice", "grocery")):
        preferred_group = "খাদ্য"
    elif any(word in normalized for word in ("beauty", "cosmetic", "skincare")):
        preferred_group = "বিউটি"
    elif any(word in normalized for word in ("gadget", "electronics")):
        preferred_group = "গ্যাজেট"

    groups = DEMO_WEBSITE_GROUPS
    if preferred_group:
        groups = sorted(
            DEMO_WEBSITE_GROUPS,
            key=lambda item: 0 if preferred_group in item[0] else 1,
        )

    links: list[str] = []
    for _title, urls in groups:
        for url in urls:
            if url not in links:
                links.append(url)
            if len(links) >= limit:
                return links
    return links
