import time

import requests

from bot.config import (
    EBITANS_LARAVEL_API_BASE_URL,
    EBITANS_LARAVEL_API_TOKEN,
    SALES_REPLY_ENGINE_REMOTE_CACHE_SECONDS,
    SALES_REPLY_ENGINE_REMOTE_SYNC_ENABLED,
    WHATSAPP_GATEWAY_TENANT_PROJECT_KEY,
)
from bot.db import get_connection
from bot.utils import normalize_text
from bot.whatsapp_tenant_guard import require_allowed_whatsapp_gateway_tenant_id


DEFAULT_SETTINGS = {
    "sales_prompt_variant": "default",
    "sales_reply_engine": "legacy",
    "whatsapp_paid_list_names": "Paid",
    "whatsapp_partial_paid_list_names": "Partial Paid,Partially Paid",
}

SALES_REPLY_ENGINES = {"legacy", "v2"}
_REMOTE_ENGINE_CACHE = {
    "value": "",
    "expires_at": 0.0,
}


def get_app_setting(key: str, default: str = "") -> str:
    normalized_key = normalize_text(key)
    if not normalized_key:
        return default

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT setting_value
            FROM app_settings
            WHERE setting_key = ?
        """, (normalized_key,))
        row = cursor.fetchone()

    if not row:
        return default

    return normalize_text(row["setting_value"] or default)


def set_app_setting(key: str, value: str) -> str:
    normalized_key = normalize_text(key)
    normalized_value = normalize_text(value)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM app_settings
            WHERE setting_key = ?
        """, (normalized_key,))
        cursor.execute("""
            INSERT INTO app_settings (setting_key, setting_value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
        """, (normalized_key, normalized_value))
        conn.commit()

    return normalized_value


def _setting_key_suffix(value: str) -> str:
    normalized = normalize_text(value).lower()
    safe = []
    for ch in normalized:
        if ch.isalnum():
            safe.append(ch)
        elif ch in {"-", "_", ".", " "}:
            safe.append("_")
    suffix = "".join(safe).strip("_")
    return suffix or "default"


def whatsapp_gateway_tenant_setting_key(project_key: str = "") -> str:
    suffix = _setting_key_suffix(project_key or WHATSAPP_GATEWAY_TENANT_PROJECT_KEY)
    return f"whatsapp_gateway_otp_tenant_id_{suffix}"


def get_whatsapp_gateway_tenant_id(project_key: str = "") -> str:
    return get_app_setting(whatsapp_gateway_tenant_setting_key(project_key), "")


def set_whatsapp_gateway_tenant_id(tenant_id: str, project_key: str = "") -> str:
    normalized_tenant = require_allowed_whatsapp_gateway_tenant_id(tenant_id)
    return set_app_setting(whatsapp_gateway_tenant_setting_key(project_key), normalized_tenant)


def get_sales_prompt_variant() -> str:
    return get_app_setting(
        "sales_prompt_variant",
        DEFAULT_SETTINGS["sales_prompt_variant"],
    ) or DEFAULT_SETTINGS["sales_prompt_variant"]


def set_sales_prompt_variant(variant: str) -> str:
    return set_app_setting("sales_prompt_variant", variant)


def get_sales_reply_engine() -> str:
    remote_engine = _get_remote_sales_reply_engine()
    if remote_engine:
        return remote_engine

    engine = get_app_setting(
        "sales_reply_engine",
        DEFAULT_SETTINGS["sales_reply_engine"],
    ).lower()
    return engine if engine in SALES_REPLY_ENGINES else DEFAULT_SETTINGS["sales_reply_engine"]


def set_sales_reply_engine(engine: str) -> str:
    normalized_engine = normalize_text(engine).lower()
    if normalized_engine not in SALES_REPLY_ENGINES:
        raise ValueError("Invalid sales reply engine")
    return set_app_setting("sales_reply_engine", normalized_engine)


def _get_remote_sales_reply_engine() -> str:
    if not SALES_REPLY_ENGINE_REMOTE_SYNC_ENABLED or not EBITANS_LARAVEL_API_BASE_URL:
        return ""

    now = time.time()
    cached_value = normalize_text(_REMOTE_ENGINE_CACHE.get("value") or "").lower()
    if now < float(_REMOTE_ENGINE_CACHE.get("expires_at") or 0):
        return cached_value if cached_value in SALES_REPLY_ENGINES else ""

    _REMOTE_ENGINE_CACHE["expires_at"] = now + max(SALES_REPLY_ENGINE_REMOTE_CACHE_SECONDS, 1)
    _REMOTE_ENGINE_CACHE["value"] = ""

    url = f"{EBITANS_LARAVEL_API_BASE_URL.rstrip('/')}/sales/reply-engine"
    headers = {"Accept": "application/json"}
    if EBITANS_LARAVEL_API_TOKEN:
        headers["Authorization"] = f"Bearer {EBITANS_LARAVEL_API_TOKEN}"
        headers["X-Admin-Token"] = EBITANS_LARAVEL_API_TOKEN

    try:
        response = requests.get(url, headers=headers, timeout=1.5)
        payload = response.json() if response.content else {}
    except Exception:
        return ""

    if not response.ok or not payload.get("success"):
        return ""

    engine = normalize_text(payload.get("active_engine") or "").lower()
    if engine not in SALES_REPLY_ENGINES:
        return ""

    _REMOTE_ENGINE_CACHE["value"] = engine
    return engine


def get_whatsapp_paid_list_names() -> str:
    return get_app_setting(
        "whatsapp_paid_list_names",
        DEFAULT_SETTINGS["whatsapp_paid_list_names"],
    ) or DEFAULT_SETTINGS["whatsapp_paid_list_names"]


def set_whatsapp_paid_list_names(value: str) -> str:
    return set_app_setting(
        "whatsapp_paid_list_names",
        normalize_text(value) or DEFAULT_SETTINGS["whatsapp_paid_list_names"],
    )


def get_whatsapp_partial_paid_list_names() -> str:
    return get_app_setting(
        "whatsapp_partial_paid_list_names",
        DEFAULT_SETTINGS["whatsapp_partial_paid_list_names"],
    ) or DEFAULT_SETTINGS["whatsapp_partial_paid_list_names"]


def set_whatsapp_partial_paid_list_names(value: str) -> str:
    return set_app_setting(
        "whatsapp_partial_paid_list_names",
        normalize_text(value) or DEFAULT_SETTINGS["whatsapp_partial_paid_list_names"],
    )
