from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

from bot.lead_manager import get_lead_by_session
from bot.lead_memory_manager import (
    get_active_lead_memory,
    get_any_active_lead_memory,
    get_latest_lead_summary,
)
from bot.memory import get_sales_history_records
from bot.sales_v2.customer_tracker import get_customer_state
from bot.utils import normalize_text


def _readonly_mapping(value: dict | None) -> Mapping[str, Any]:
    return MappingProxyType(dict(value or {}))


@dataclass(frozen=True)
class SharedSalesMemory:
    """Read-only view of the existing sales memory used by V2."""

    session_id: str
    lead_memory: Mapping[str, Any]
    archived_summary: Mapping[str, Any]
    lead: Mapping[str, Any]
    customer_state: Mapping[str, Any]
    history: tuple[Mapping[str, Any], ...]

    def as_context(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "lead_memory": dict(self.lead_memory),
            "archived_summary": dict(self.archived_summary),
            "lead": dict(self.lead),
            "customer_state": dict(self.customer_state),
            "history": [dict(item) for item in self.history],
        }


def load_shared_sales_memory(session_id: str, history_limit: int = 12) -> SharedSalesMemory:
    normalized_session_id = normalize_text(session_id)
    if not normalized_session_id:
        raise ValueError("session_id is required")

    safe_history_limit = max(1, min(int(history_limit or 12), 50))
    lead_memory = get_active_lead_memory(normalized_session_id, "sales")
    if not lead_memory:
        lead_memory = get_any_active_lead_memory(normalized_session_id)

    history = tuple(
        _readonly_mapping(item)
        for item in get_sales_history_records(
            normalized_session_id,
            limit=safe_history_limit,
        )
    )
    return SharedSalesMemory(
        session_id=normalized_session_id,
        lead_memory=_readonly_mapping(lead_memory),
        archived_summary=_readonly_mapping(
            get_latest_lead_summary(normalized_session_id, "sales")
        ),
        lead=_readonly_mapping(get_lead_by_session(normalized_session_id)),
        customer_state=_readonly_mapping(get_customer_state(normalized_session_id)),
        history=history,
    )
