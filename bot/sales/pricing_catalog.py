"""
Live subscription packages for sales replies.

Source of truth: Laravel GET /react-admin-api/public/landing/plans
Fallback: local PACKAGES tuple in phase1_knowledge.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from typing import Any

import requests

from bot.config import (
    EBITANS_LARAVEL_API_BASE_URL,
    EBITANS_LARAVEL_API_TIMEOUT,
    EBITANS_LARAVEL_API_TOKEN,
    ECOMMERCEX_LARAVEL_PLANS_PATH,
)
from bot.sales_v2.phase1_knowledge import PACKAGES, PackageInfo
from bot.utils import normalize_text

_CACHE_LOCK = threading.Lock()
_CACHE_PACKAGES: list[dict[str, Any]] | None = None
_CACHE_MONO: float = 0.0
_CACHE_SECONDS = int(os.getenv("ECOMMERCEX_PLANS_CACHE_SECONDS", "300"))


@dataclass(frozen=True)
class LivePackage:
    key: str
    label: str
    monthly: float
    first_month: float
    yearly: float
    product_limit: int | None
    features: tuple[str, ...] = ()


def _normalize_package_key(name: str) -> str:
    text = normalize_text(name or "").lower().replace("_", " ").replace("-", " ")
    if "standard plus" in text or "standard+" in text:
        return "standard_plus"
    if "premium" in text:
        return "premium"
    if "standard" in text:
        return "standard"
    if "basic" in text:
        return "basic"
    return text.replace(" ", "_")[:40]


def _coerce_limit(raw_limits: Any) -> int | None:
    if not isinstance(raw_limits, dict):
        return None
    upload = raw_limits.get("upload_file_limit")
    try:
        value = int(upload)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _parse_packages_payload(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    packages = data.get("packages")
    if isinstance(packages, list):
        return [item for item in packages if isinstance(item, dict)]
    if isinstance(data.get("data"), list):
        return [item for item in data["data"] if isinstance(item, dict)]
    return []


def _fetch_remote_packages() -> list[dict[str, Any]]:
    base = normalize_text(EBITANS_LARAVEL_API_BASE_URL)
    if not base:
        return []
    path = ECOMMERCEX_LARAVEL_PLANS_PATH
    url = f"{base.rstrip('/')}{path}"
    headers = {"Accept": "application/json"}
    token = normalize_text(EBITANS_LARAVEL_API_TOKEN)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.get(url, headers=headers, timeout=EBITANS_LARAVEL_API_TIMEOUT)
        response.raise_for_status()
        return _parse_packages_payload(response.json())
    except Exception:
        return []


def _fallback_packages() -> list[LivePackage]:
    return [
        LivePackage(
            key=package.key,
            label=package.label,
            monthly=float(package.monthly),
            first_month=float(package.monthly),
            yearly=float(package.yearly),
            product_limit=package.product_limit,
        )
        for package in PACKAGES
    ]


def _normalize_live_packages(raw_items: list[dict[str, Any]]) -> list[LivePackage]:
    out: list[LivePackage] = []
    for item in raw_items:
        label = normalize_text(str(item.get("name") or ""))
        if not label:
            continue
        try:
            monthly = float(item.get("price_monthly") or 0)
        except (TypeError, ValueError):
            monthly = 0.0
        try:
            first_month = float(item.get("first_month_price") or monthly)
        except (TypeError, ValueError):
            first_month = monthly
        try:
            yearly = float(item.get("price_yearly") or 0)
        except (TypeError, ValueError):
            yearly = 0.0
        features = tuple(
            normalize_text(str(feature))
            for feature in (item.get("features") or [])
            if normalize_text(str(feature))
        )
        out.append(
            LivePackage(
                key=_normalize_package_key(label),
                label=label,
                monthly=monthly,
                first_month=first_month,
                yearly=yearly,
                product_limit=_coerce_limit(item.get("limits")),
                features=features[:6],
            )
        )
    return out


def get_live_packages(*, force_refresh: bool = False) -> list[LivePackage]:
    global _CACHE_PACKAGES, _CACHE_MONO
    now = time.monotonic()
    with _CACHE_LOCK:
        if (
            not force_refresh
            and _CACHE_PACKAGES is not None
            and (now - _CACHE_MONO) < _CACHE_SECONDS
        ):
            return _normalize_live_packages(_CACHE_PACKAGES)

    remote = _fetch_remote_packages()
    if remote:
        with _CACHE_LOCK:
            _CACHE_PACKAGES = remote
            _CACHE_MONO = now
        normalized = _normalize_live_packages(remote)
        if normalized:
            return normalized

    return _fallback_packages()


def recommend_live_package(sku_count: int | None) -> LivePackage | None:
    if sku_count is None:
        return None
    packages = get_live_packages()
    for package in packages:
        if package.product_limit is None or sku_count <= package.product_limit:
            return package
    return packages[-1] if packages else None


def format_bdt(amount: float | int) -> str:
    try:
        value = int(round(float(amount or 0)))
    except (TypeError, ValueError):
        value = 0
    return f"{value:,}"


def build_short_pricing_summary(
    *,
    sku_count: int | None = None,
    asks_monthly_yearly: bool = False,
) -> str:
    packages = get_live_packages()
    if not packages:
        return "Package pricing details website-এ দেখতে পারবেন।"

    recommended = recommend_live_package(sku_count)
    if recommended and sku_count is not None:
        return (
            f"আপনার {sku_count}টা product-এর জন্য *{recommended.label}* package fit হবে — "
            f"monthly *{format_bdt(recommended.first_month)} টাকা* থেকে, "
            f"yearly *{format_bdt(recommended.yearly)} টাকা*।"
        )

    starter = packages[0]
    top = packages[-1]
    if asks_monthly_yearly:
        return (
            f"monthly *{format_bdt(starter.first_month)}–{format_bdt(top.monthly)} টাকা*, "
            f"yearly *{format_bdt(starter.yearly)}–{format_bdt(top.yearly)} টাকা* পর্যন্ত package আছে।"
        )
    return (
        f"package monthly *{format_bdt(starter.first_month)} টাকা* থেকে শুরু; "
        f"yearly option-ও আছে।"
    )
