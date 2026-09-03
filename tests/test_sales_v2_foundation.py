import unittest
from unittest.mock import Mock, patch

from bot.sales_v2.dispatcher import dispatch_sales_message
from bot.sales_v2.memory_adapter import load_shared_sales_memory


class SalesV2FoundationTests(unittest.TestCase):
    @patch("bot.sales_v2.dispatcher.get_sales_reply_engine", return_value="legacy")
    def test_legacy_setting_routes_to_legacy_handler(self, _engine):
        legacy = Mock(return_value={"reply": "legacy"})

        result = dispatch_sales_message("session-1", "hello", legacy_handler=legacy)

        self.assertEqual(result["reply_engine"], "legacy")
        self.assertEqual(result["reply_engine_requested"], "legacy")
        legacy.assert_called_once_with(
            "session-1",
            "hello",
            consolidate_extra_auto_replies=False,
        )

    @patch("bot.app_settings.requests.get")
    def test_sales_reply_engine_can_sync_from_laravel_admin(self, http_get):
        from bot import app_settings

        app_settings._REMOTE_ENGINE_CACHE["value"] = ""
        app_settings._REMOTE_ENGINE_CACHE["expires_at"] = 0
        response = type("Response", (), {})()
        response.ok = True
        response.content = b"{}"
        response.json = lambda: {"success": True, "active_engine": "v2"}
        http_get.return_value = response

        with patch.object(app_settings, "SALES_REPLY_ENGINE_REMOTE_SYNC_ENABLED", True), \
             patch.object(app_settings, "EBITANS_LARAVEL_API_BASE_URL", "https://admin.example.test/api"), \
             patch.object(app_settings, "EBITANS_LARAVEL_API_TOKEN", "token"):
            self.assertEqual(app_settings.get_sales_reply_engine(), "v2")

    @patch("bot.app_settings.requests.get", side_effect=RuntimeError("network down"))
    def test_sales_reply_engine_remote_failure_falls_back_to_local(self, _http_get):
        from bot import app_settings

        app_settings._REMOTE_ENGINE_CACHE["value"] = ""
        app_settings._REMOTE_ENGINE_CACHE["expires_at"] = 0

        with patch.object(app_settings, "SALES_REPLY_ENGINE_REMOTE_SYNC_ENABLED", True), \
             patch.object(app_settings, "EBITANS_LARAVEL_API_BASE_URL", "https://admin.example.test/api"), \
             patch.object(app_settings, "get_app_setting", return_value="legacy"):
            self.assertEqual(app_settings.get_sales_reply_engine(), "legacy")

    @patch("bot.sales_v2.dispatcher.is_sales_v2_ready", return_value=False)
    @patch("bot.sales_v2.dispatcher.get_sales_reply_engine", return_value="v2")
    def test_unfinished_v2_safely_falls_back_to_legacy(self, _engine, _ready):
        legacy = Mock(return_value={"reply": "safe reply"})

        result = dispatch_sales_message("session-2", "price?", legacy_handler=legacy)

        self.assertEqual(result["reply_engine_requested"], "v2")
        self.assertEqual(result["reply_engine"], "legacy")
        self.assertEqual(result["reply_engine_fallback_reason"], "v2_not_ready")

    @patch("bot.sales_v2.dispatcher.process_sales_v2_message")
    @patch("bot.sales_v2.dispatcher.is_sales_v2_ready", return_value=True)
    @patch("bot.sales_v2.dispatcher.get_sales_reply_engine", return_value="v2")
    def test_ready_v2_routes_without_calling_legacy(self, _engine, _ready, process_v2):
        process_v2.return_value = {"reply": "v2"}
        legacy = Mock()

        result = dispatch_sales_message("session-3", "demo", legacy_handler=legacy)

        self.assertEqual(result["reply_engine"], "v2")
        legacy.assert_not_called()
        process_v2.assert_called_once()

    @patch("bot.sales_v2.memory_adapter.get_lead_by_session")
    @patch("bot.sales_v2.memory_adapter.get_customer_state")
    @patch("bot.sales_v2.memory_adapter.get_sales_history_records")
    @patch("bot.sales_v2.memory_adapter.get_latest_lead_summary")
    @patch("bot.sales_v2.memory_adapter.get_any_active_lead_memory")
    @patch("bot.sales_v2.memory_adapter.get_active_lead_memory")
    def test_shared_memory_adapter_reads_existing_sources_without_writes(
        self,
        active_memory,
        any_memory,
        latest_summary,
        history,
        customer_state,
        lead,
    ):
        active_memory.return_value = {"business_type": "fashion"}
        latest_summary.return_value = {"summary_text": "Asked about pricing"}
        history.return_value = [{"role": "user", "content": "price?"}]
        lead.return_value = {"status": "active"}
        customer_state.return_value = {
            "user_type": "returning_unpaid_customer",
            "payment_state": "unpaid",
        }

        snapshot = load_shared_sales_memory(" session-4 ", history_limit=8)

        self.assertEqual(snapshot.session_id, "session-4")
        self.assertEqual(snapshot.lead_memory["business_type"], "fashion")
        self.assertEqual(snapshot.history[0]["content"], "price?")
        self.assertEqual(snapshot.customer_state["user_type"], "returning_unpaid_customer")
        active_memory.assert_called_once_with("session-4", "sales")
        any_memory.assert_not_called()
        history.assert_called_once_with("session-4", limit=8)

        with self.assertRaises(TypeError):
            snapshot.lead_memory["business_type"] = "changed"


if __name__ == "__main__":
    unittest.main()
