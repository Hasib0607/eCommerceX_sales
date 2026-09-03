from collections.abc import Callable

from bot.app_settings import get_sales_reply_engine
from bot.sales_v2.orchestrator import (
    SalesV2NotEligibleError,
    is_sales_v2_ready,
    process_sales_v2_message,
)


def _with_engine_metadata(
    result,
    *,
    requested_engine: str,
    active_engine: str,
    fallback_reason: str = "",
):
    if not isinstance(result, dict):
        return result

    enriched = dict(result)
    enriched["reply_engine_requested"] = requested_engine
    enriched["reply_engine"] = active_engine
    if fallback_reason:
        enriched["reply_engine_fallback_reason"] = fallback_reason
    return enriched


def dispatch_sales_message(
    session_id: str,
    user_message: str,
    *,
    legacy_handler: Callable,
    consolidate_extra_auto_replies: bool = False,
):
    requested_engine = get_sales_reply_engine()

    if requested_engine != "v2":
        result = legacy_handler(
            session_id,
            user_message,
            consolidate_extra_auto_replies=consolidate_extra_auto_replies,
        )
        return _with_engine_metadata(
            result,
            requested_engine="legacy",
            active_engine="legacy",
        )

    if not is_sales_v2_ready():
        result = legacy_handler(
            session_id,
            user_message,
            consolidate_extra_auto_replies=consolidate_extra_auto_replies,
        )
        return _with_engine_metadata(
            result,
            requested_engine="v2",
            active_engine="legacy",
            fallback_reason="v2_not_ready",
        )

    try:
        result = process_sales_v2_message(
            session_id,
            user_message,
            consolidate_extra_auto_replies=consolidate_extra_auto_replies,
        )
    except SalesV2NotEligibleError as exc:
        result = legacy_handler(
            session_id,
            user_message,
            consolidate_extra_auto_replies=consolidate_extra_auto_replies,
        )
        return _with_engine_metadata(
            result,
            requested_engine="v2",
            active_engine="legacy",
            fallback_reason=str(exc) or "v2_not_eligible",
        )
    return _with_engine_metadata(
        result,
        requested_engine="v2",
        active_engine="v2",
    )
