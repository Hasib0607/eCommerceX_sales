from bot.config import WHATSAPP_GATEWAY_ALLOWED_TENANT_IDS
from bot.utils import normalize_text


def allowed_whatsapp_gateway_tenant_ids() -> set[str]:
    return {
        normalize_text(item)
        for item in str(WHATSAPP_GATEWAY_ALLOWED_TENANT_IDS or "").split(",")
        if normalize_text(item)
    }


def is_allowed_whatsapp_gateway_tenant_id(tenant_id: str) -> bool:
    normalized = normalize_text(tenant_id)
    allowed = allowed_whatsapp_gateway_tenant_ids()
    return bool(normalized and allowed and normalized in allowed)


def require_allowed_whatsapp_gateway_tenant_id(tenant_id: str) -> str:
    normalized = normalize_text(tenant_id)
    if not normalized:
        raise ValueError("gateway_tenant_id is required; refusing tenantless WhatsApp operation")
    if not is_allowed_whatsapp_gateway_tenant_id(normalized):
        allowed_text = ", ".join(sorted(allowed_whatsapp_gateway_tenant_ids())) or "none"
        raise ValueError(
            f"WhatsApp gateway tenant {normalized} is not allowed for this bot; allowed tenant: {allowed_text}"
        )
    return normalized


def extract_whatsapp_gateway_tenant_id(payload: dict) -> str:
    if not isinstance(payload, dict):
        return ""

    sources = [payload]
    for key in ("data", "payload", "message", "messages", "key", "messageKey", "message_key"):
        value = payload.get(key)
        if isinstance(value, dict):
            sources.append(value)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            sources.append(value[0])

    # One extra nested pass covers common Baileys shapes: data.key.tenantId.
    for source in list(sources):
        for key in ("key", "messageKey", "message_key"):
            nested = source.get(key) if isinstance(source, dict) else None
            if isinstance(nested, dict):
                sources.append(nested)

    for source in sources:
        for key in ("tenantId", "tenant_id", "gateway_tenant_id"):
            value = source.get(key)
            if value is not None and not isinstance(value, dict):
                tenant_id = normalize_text(value)
                if tenant_id:
                    return tenant_id
    return ""
