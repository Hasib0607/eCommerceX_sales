"""Isolated sales V2 engine foundation."""

from bot.sales_v2.dispatcher import dispatch_sales_message
from bot.sales_v2.customer_tracker import (
    get_customer_state,
    record_customer_inbound_event,
    refresh_customer_tracking,
)
from bot.sales_v2.memory_adapter import SharedSalesMemory, load_shared_sales_memory
from bot.sales_v2.orchestrator import is_sales_v2_ready, process_sales_v2_message

__all__ = [
    "SharedSalesMemory",
    "dispatch_sales_message",
    "get_customer_state",
    "is_sales_v2_ready",
    "load_shared_sales_memory",
    "process_sales_v2_message",
    "record_customer_inbound_event",
    "refresh_customer_tracking",
]
