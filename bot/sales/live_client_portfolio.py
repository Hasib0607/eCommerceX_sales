"""
Live client showcase URLs for sales prompts (design trust when demo is not liked).

**Source of truth (production):** Laravel API — your React admin edits DB; Laravel exposes GET;
this bot caches responses. No URL list in bot `.env` (optional dev fallbacks below).

**Laravel contract (follow your existing API style — adjust path if your routes differ):**

  GET `{EBITANS_LARAVEL_API_BASE_URL}{EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH}`

  Headers (optional token, same pattern as your other bot-facing routes):
  - `Accept: application/json`
  - `Authorization: Bearer <EBITANS_LARAVEL_API_TOKEN>`  (omit if route is public)

  Response — any of these shapes is accepted (first non-empty wins):
  - `{"success": true, "urls": ["https://a.com", ...]}`
  - `{"success": true, "data": ["https://a.com", ...]}`
  - `{"success": true, "data": [{"url": "https://a.com", "label": "..."}, ...]}`
  - `{"urls": [...]}`  (strings or objects with `url` / `website_url` / `link`)

  Only `https://` or `http://` strings are kept; deduped; max 12 for prompt size.

**React / Laravel (your work):**
- CRUD UI for rows: `url`, optional `title`, `sort_order`, `is_active`.
- Laravel route returns active URLs sorted (same JSON envelope as your other `success` APIs).
- When links change, only DB + cache TTL (default 5 min) — bot picks up after cache expires or restart.

**Dev fallback (optional, no Laravel):** `SALES_LIVE_CLIENT_URLS` or `SALES_LIVE_CLIENT_URLS_JSON` — see `_urls_from_csv_env` / `_urls_from_json_file`.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import requests

from bot.config import (
    EBITANS_LARAVEL_API_BASE_URL,
    EBITANS_LARAVEL_API_TIMEOUT,
    EBITANS_LARAVEL_API_TOKEN,
    EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH,
    EBITANS_LARAVEL_SHOWCASE_CACHE_SECONDS,
)
from bot.utils import normalize_text

_CACHE_LOCK = threading.Lock()
_CACHE_URLS: list[str] | None = None
_CACHE_ITEMS: list[dict[str, str]] | None = None
_CACHE_MONO: float = 0.0


def _urls_from_csv_env() -> list[str]:
    raw = (os.getenv("SALES_LIVE_CLIENT_URLS") or "").strip()
    if not raw:
        return []
    out: list[str] = []
    for part in raw.split(","):
        u = normalize_text(part)
        if u.lower().startswith("http"):
            out.append(u)
    return out


def _urls_from_json_file() -> list[str]:
    path = normalize_text(os.getenv("SALES_LIVE_CLIENT_URLS_JSON") or "")
    if not path:
        return []
    p = Path(path)
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return _normalize_url_list(data)


def _normalize_url_list(raw: list[Any]) -> list[str]:
    out: list[str] = []
    for item in raw:
        if isinstance(item, str):
            u = normalize_text(item)
            if u.lower().startswith("http"):
                out.append(u)
        elif isinstance(item, dict):
            u = normalize_text(
                str(item.get("url") or item.get("website_url") or item.get("link") or "")
            )
            if u.lower().startswith("http"):
                out.append(u)
    return out


def _normalize_item_list(raw: list[Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, str):
            url = normalize_text(item)
            if url.lower().startswith("http"):
                out.append({"title": "", "url": url})
        elif isinstance(item, dict):
            url = normalize_text(
                str(item.get("url") or item.get("website_url") or item.get("link") or "")
            )
            if not url.lower().startswith("http"):
                continue
            title = normalize_text(
                str(item.get("title") or item.get("label") or item.get("name") or "")
            )
            out.append({
                "title": title,
                "url": url,
                "video_url": normalize_text(str(item.get("video_url") or item.get("videoUrl") or "")),
                "video_title": normalize_text(str(item.get("video_title") or item.get("videoTitle") or "")),
                "feature_tag": normalize_text(str(item.get("feature_tag") or item.get("featureTag") or "")).lower(),
                "business_type": normalize_text(str(item.get("business_type") or item.get("businessType") or "")).lower(),
                "content_type": normalize_text(str(item.get("content_type") or item.get("contentType") or "live_client")).lower(),
                "description": normalize_text(str(item.get("description") or item.get("note") or "")),
            })
    return out


def _extract_urls_from_json_dict(data: dict[str, Any]) -> list[str]:
    if data.get("success") is False:
        return []

    for key in ("urls", "links", "items"):
        raw = data.get(key)
        if isinstance(raw, list) and raw:
            return _normalize_url_list(raw)

    inner = data.get("data")
    if isinstance(inner, list) and inner:
        return _normalize_url_list(inner)
    if isinstance(inner, dict):
        for key in ("urls", "links", "items"):
            raw = inner.get(key)
            if isinstance(raw, list) and raw:
                return _normalize_url_list(raw)

    return []


def _extract_items_from_json_dict(data: dict[str, Any]) -> list[dict[str, str]]:
    if data.get("success") is False:
        return []

    for key in ("items", "data", "urls", "links"):
        raw = data.get(key)
        if isinstance(raw, list) and raw:
            items = _normalize_item_list(raw)
            if items:
                return items

    inner = data.get("data")
    if isinstance(inner, dict):
        for key in ("items", "urls", "links"):
            raw = inner.get(key)
            if isinstance(raw, list) and raw:
                items = _normalize_item_list(raw)
                if items:
                    return items

    return []


def _fetch_live_client_urls_from_laravel() -> list[str]:
    base = normalize_text(EBITANS_LARAVEL_API_BASE_URL or "")
    if not base:
        return []

    path = EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH or "/api/bot/sales/live-client-showcase-urls"
    normalized_base = base.rstrip("/")
    normalized_path = (path or "").strip()
    if not normalized_path.startswith("/"):
        normalized_path = "/" + normalized_path
    if normalized_base.endswith("/api") and normalized_path.startswith("/api/"):
        normalized_path = normalized_path[len("/api"):]
    url = f"{normalized_base}{normalized_path}"
    headers: dict[str, str] = {"Accept": "application/json"}
    token = normalize_text(EBITANS_LARAVEL_API_TOKEN or "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-Authorization"] = f"Bearer {token}"

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=max(3, int(EBITANS_LARAVEL_API_TIMEOUT or 12)),
        )
        if not response.ok:
            print(f"[laravel_showcase] GET {url} failed http={response.status_code}")
            return []
        payload = response.json()
    except Exception as exc:
        print(f"[laravel_showcase] GET {url} error: {exc}")
        return []

    if isinstance(payload, list):
        urls = _normalize_url_list(payload)
        print(f"[laravel_showcase] GET {url} success count={len(urls)} source=list")
        return urls
    if isinstance(payload, dict):
        urls = _extract_urls_from_json_dict(payload)
        print(f"[laravel_showcase] GET {url} success count={len(urls)} source=dict")
        return urls
    return []


def _fetch_live_client_items_from_laravel() -> list[dict[str, str]]:
    base = normalize_text(EBITANS_LARAVEL_API_BASE_URL or "")
    if not base:
        return []

    path = EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH or "/api/bot/sales/live-client-showcase-urls"
    normalized_base = base.rstrip("/")
    normalized_path = (path or "").strip()
    if not normalized_path.startswith("/"):
        normalized_path = "/" + normalized_path
    if normalized_base.endswith("/api") and normalized_path.startswith("/api/"):
        normalized_path = normalized_path[len("/api"):]
    url = f"{normalized_base}{normalized_path}"
    headers: dict[str, str] = {"Accept": "application/json"}
    token = normalize_text(EBITANS_LARAVEL_API_TOKEN or "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-Authorization"] = f"Bearer {token}"

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=max(3, int(EBITANS_LARAVEL_API_TIMEOUT or 12)),
        )
        if not response.ok:
            print(f"[laravel_showcase] GET {url} failed http={response.status_code}")
            return []
        payload = response.json()
    except Exception as exc:
        print(f"[laravel_showcase] GET {url} error: {exc}")
        return []

    if isinstance(payload, list):
        items = _normalize_item_list(payload)
        print(f"[laravel_showcase] GET {url} success count={len(items)} source=list")
        return items
    if isinstance(payload, dict):
        items = _extract_items_from_json_dict(payload)
        print(f"[laravel_showcase] GET {url} success count={len(items)} source=dict")
        return items
    return []


def _dedupe_cap(urls: list[str], max_urls: int) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for u in urls:
        key = u.rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        ordered.append(u)
        if len(ordered) >= max_urls:
            break
    return ordered


def get_live_client_showcase_urls(max_urls: int = 12) -> list[str]:
    """
    URLs for the sales prompt. Laravel API first (cached), then optional dev env/JSON.
    """
    global _CACHE_URLS, _CACHE_ITEMS, _CACHE_MONO
    ttl = max(30, int(EBITANS_LARAVEL_SHOWCASE_CACHE_SECONDS or 300))
    now = time.monotonic()

    with _CACHE_LOCK:
        if _CACHE_URLS is not None and (now - _CACHE_MONO) < float(ttl):
            return _dedupe_cap(list(_CACHE_URLS), max_urls)

    resolved: list[str] = []
    if normalize_text(EBITANS_LARAVEL_API_BASE_URL or ""):
        items = _fetch_live_client_items_from_laravel()
        resolved = [item["url"] for item in items]
    else:
        items = []
    if not resolved:
        resolved = _urls_from_csv_env() + _urls_from_json_file()
        if resolved:
            print(f"[laravel_showcase] fallback source resolved count={len(resolved)}")
        items = [{"title": "", "url": url} for url in resolved]

    resolved = _dedupe_cap(resolved, max_urls)
    item_map = {item["url"].rstrip("/"): item for item in items if item.get("url")}
    resolved_items = [item_map[url.rstrip("/")] for url in resolved if url.rstrip("/") in item_map]
    print(f"[laravel_showcase] cache refresh final_count={len(resolved)} max_urls={max_urls}")

    with _CACHE_LOCK:
        _CACHE_URLS = list(resolved)
        _CACHE_ITEMS = list(resolved_items)
        _CACHE_MONO = time.monotonic()

    return resolved


def get_live_client_showcase_items(max_items: int = 12) -> list[dict[str, str]]:
    global _CACHE_ITEMS, _CACHE_MONO
    ttl = max(30, int(EBITANS_LARAVEL_SHOWCASE_CACHE_SECONDS or 300))
    now = time.monotonic()

    with _CACHE_LOCK:
        if _CACHE_ITEMS is not None and (now - _CACHE_MONO) < float(ttl):
            return list(_CACHE_ITEMS[:max_items])

    get_live_client_showcase_urls(max_urls=max_items)

    with _CACHE_LOCK:
        return list((_CACHE_ITEMS or [])[:max_items])


def build_negative_demo_and_portfolio_appendix() -> str:
    urls = get_live_client_showcase_urls()
    if urls:
        url_lines = "\n".join(f"  - {u}" for u in urls)
        url_section = (
            "লাইভ ক্লায়েন্ট সাইটের উদাহরণ (Laravel API থেকে আসে—নিজে থেকে লিংক invent করবেন না; এক রিপ্লাইতে সর্বোচ্চ 1–2টা):\n"
            f"{url_lines}"
        )
    else:
        url_section = (
            "লাইভ ক্লায়েন্ট লিংক Laravel API থেকে খালি বা এখনো কনফিগ নেই—শুধো *কাস্টম ডিজাইন + রেফারেন্স নেওয়া* "
            "প্রসেসটা বোঝান; লিংক বানাবেন না। (ডেভে `SALES_LIVE_CLIENT_URLS` দিলে লোকাল টেস্ট করা যায়।)"
        )

    return f"""
ডেমো / লুক না পছন্দ (customer বলে “ভালো লাগে না”, “এরকম চাই না”, “আলাদা চাই”, “লুক পছন্দ হয়নি” ইত্যাদি):

টোন ও পদক্ষেপ:
- আগে সংক্ষিপ্তভাবে acknowledge করুন (defensive না)—যেমন বুঝছি, রেফারেন্স লুক সবার মানানসই হয় না 🙂
- তারপর দুই দিক *ছোট করে* (এক রিপ্লাইতে একটা মূল question):
  1) জিজ্ঞেস করতে পারেন: আপনার মাথায় *রেফারেন্স ডিজাইন* আছে কিনা—অন্য ওয়েবসাইট, Pinterest, ইনস্টা শপ, স্ক্রিনশট, বা ব্র্যান্ড গাইড—যেটা থেকে vibe বোঝা যায়।
  2) *স্ট্রংলি* বোঝান: আমরা *design-wise সম্পূর্ণ কাস্টম* বানাই—ডেমোতে যা দেখেছেন তার বাইরেও লেআউট, টাইপোগ্রাফি, রং, সেকশন সব *আপনার পছন্দমতো*। ডেমো = শুধো স্টার্টিং আইডিয়া, ফাইনাল লুক আলাদা হতে পারে।
- নিচের লাইভ ক্লায়েন্ট লিংক থাকলে *১–২টা* দিয়ে “এরকম লাইভ সাইটও আমরা করে দিয়েছি” বলে trust বাড়াতে পারেন—অনেক লিংক একসাথে না।
- **নিষেধ:** এই পরিস্থিতিতে আর কোনো নতুন `*.ebitans.store` ডেমো স্টোর বা থিম ক্যাটালগ (`all-theme`) লিংক শেয়ার করবেন না—শুধু নিচের লাইভ ক্লায়েন্ট URL (কনফিগ/API থেকে) অথবা লিংক না থাকলে কাস্টম ডিজাইন + বাইরের রেফারেন্স চাওয়া; আলাদা ডেমো দিয়ে substitute করবেন না।

{url_section}
"""
