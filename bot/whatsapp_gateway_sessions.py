import requests

from bot.config import (
    WHATSAPP_GATEWAY_API_SECRET,
    WHATSAPP_GATEWAY_BASE_URL,
    WHATSAPP_GATEWAY_REQUEST_TIMEOUT,
)
from bot.utils import normalize_text


def _gateway_headers() -> dict:
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    secret = normalize_text(WHATSAPP_GATEWAY_API_SECRET or "")
    if secret:
        headers["x-api-secret"] = secret
    return headers


def _gateway_base_url() -> str:
    base = normalize_text(WHATSAPP_GATEWAY_BASE_URL or "").rstrip("/")
    if not base:
        raise ValueError("WHATSAPP_GATEWAY_BASE_URL is not configured.")
    return base


def get_gateway_session_status(tenant_id: str) -> dict:
    tenant_id = normalize_text(tenant_id)
    if not tenant_id:
        raise ValueError("tenant_id is required.")

    url = f"{_gateway_base_url()}/api/sessions/{tenant_id}/status"
    response = requests.get(
        url,
        headers=_gateway_headers(),
        timeout=min(WHATSAPP_GATEWAY_REQUEST_TIMEOUT, 30),
    )
    response.raise_for_status()
    return response.json()


def create_gateway_session(tenant_id: str, force_new: bool = False) -> dict:
    tenant_id = normalize_text(tenant_id)
    if not tenant_id:
        raise ValueError("tenant_id is required.")

    url = f"{_gateway_base_url()}/api/sessions/create"
    response = requests.post(
        url,
        json={"tenantId": tenant_id, "forceNew": bool(force_new)},
        headers=_gateway_headers(),
        timeout=min(WHATSAPP_GATEWAY_REQUEST_TIMEOUT, 30),
    )
    response.raise_for_status()
    return response.json()


def logout_gateway_session(tenant_id: str) -> dict:
    tenant_id = normalize_text(tenant_id)
    if not tenant_id:
        raise ValueError("tenant_id is required.")

    url = f"{_gateway_base_url()}/api/sessions/{tenant_id}/logout"
    response = requests.post(
        url,
        json={},
        headers=_gateway_headers(),
        timeout=min(WHATSAPP_GATEWAY_REQUEST_TIMEOUT, 30),
    )
    response.raise_for_status()
    return response.json()
