import os
import tempfile
import unittest
from unittest.mock import patch

import app
from bot import db
from bot.customer_typing_state import (
    is_customer_chat_blocking,
    set_customer_chat_presence,
)
from bot.incoming_buffer_manager import merge_buffered_messages
from bot.whatsapp_gateway_webhook import (
    extract_chat_state_for_realtime,
    is_chat_state_gateway_event,
)


class TypingAwareBatchingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "bot.db")
        self.db_patches = (
            patch.object(db, "DATABASE_BACKEND", "sqlite"),
            patch.object(db, "DATABASE_PATH", self.db_path),
        )
        for active_patch in self.db_patches:
            active_patch.start()
        db.init_db()

    def tearDown(self):
        for active_patch in reversed(self.db_patches):
            active_patch.stop()
        self.temp_dir.cleanup()

    def test_exact_gateway_composing_payload_is_supported(self):
        payload = {
            "event": "whatsapp.incoming_chat_state",
            "tenantId": "tenant_demo_1",
            "remoteJid": "8801XXXXXXXXX@s.whatsapp.net",
            "senderJid": "8801XXXXXXXXX@s.whatsapp.net",
            "chatState": "composing",
            "timestamp": 1710000000000,
        }

        self.assertTrue(is_chat_state_gateway_event(payload))
        state = extract_chat_state_for_realtime(payload)
        self.assertEqual(state["session_id"], "8801XXXXXXXXX")
        self.assertTrue(state["composing"])
        self.assertFalse(state["recording"])

    def test_composing_does_not_expire_until_paused_or_message(self):
        session_id = "8801700000000"
        set_customer_chat_presence(session_id, "sales", True, False)
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE customer_chat_presence SET updated_at = '2000-01-01 00:00:00' WHERE session_id = ?",
                (session_id,),
            )
            conn.commit()

        self.assertTrue(is_customer_chat_blocking(session_id, "sales"))
        set_customer_chat_presence(session_id, "sales", False, False)
        self.assertFalse(is_customer_chat_blocking(session_id, "sales"))

    def test_multiple_fragments_merge_in_order(self):
        merged = merge_buffered_messages([
            {"content": "আমি নতুন business শুরু করবো"},
            {"content": "product হবে পোশাক"},
            {"content": "price কত?"},
        ])

        self.assertEqual(
            merged,
            "আমি নতুন business শুরু করবো product হবে পোশাক price কত?",
        )

    def test_multi_row_batch_requests_one_consolidated_reply(self):
        rows = [
            {"id": 1, "content": "প্রথম message"},
            {"id": 2, "content": "দ্বিতীয় message"},
        ]
        with (
            patch("app.is_manual_takeover_active", return_value=False),
            patch("app.is_handoff_active", return_value=False),
            patch("app.is_customer_chat_blocking", return_value=False),
            patch("app.claim_incoming_batch", return_value=rows),
            patch("app.mark_incoming_batch_processed") as mark_processed,
            patch("app.handle_incoming_text_message", return_value={"success": True}) as handle,
        ):
            result = app.process_buffered_batch_for_session("batch-1", "sales")

        self.assertTrue(result["processed"])
        self.assertEqual(result["row_count"], 2)
        handle.assert_called_once_with(
            session_id="batch-1",
            bot_type="sales",
            user_message="প্রথম message দ্বিতীয় message",
            single_reply_only=True,
        )
        mark_processed.assert_called_once_with([1, 2])

    def test_gateway_webhook_ignores_non_ebitans_tenant(self):
        payload = {
            "event": "whatsapp.message",
            "tenantId": "72",
            "remoteJid": "8801700000000@s.whatsapp.net",
            "messageId": "foreign-tenant-message-1",
            "text": "Hello",
        }
        with (
            patch.object(app, "WHATSAPP_GATEWAY_API_SECRET", ""),
            patch("app.handle_incoming_text_message") as handle,
        ):
            response = app.app.test_client().post(
                "/webhook/whatsapp-gateway",
                json=payload,
            )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["ignored"])
        self.assertEqual(body["reason"], "tenant_not_allowed")
        self.assertEqual(body["tenantId"], "72")
        self.assertEqual(body["allowed_tenant_ids"], ["79"])
        handle.assert_not_called()

    def test_generic_ad_info_gets_service_opener_without_demo_or_offer(self):
        result = app.process_sales_message(
            "generic-info-first-contact",
            "Hello! Can I get more info on this?",
        )
        all_reply_text = "\n".join([
            result.get("reply") or "",
            *(result.get("extra_auto_replies") or []),
        ])

        self.assertTrue(result["reply_source"].startswith("generic_info_first_contact"))
        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", all_reply_text)
        self.assertIn("custom ও theme-based eCommerce website development service", all_reply_text)
        self.assertIn("monthly বা yearly subscription plan", all_reply_text)
        self.assertNotIn("demo/reference দেখে নেওয়াই ভালো", all_reply_text)
        self.assertNotIn("special offer", all_reply_text)
        self.assertEqual(all_reply_text.count("?"), 1)

    def test_first_contact_demo_keeps_intro_and_asks_related_category(self):
        result = app.process_sales_message(
            "demo-intent-first-contact",
            "Hi, আমি চাই আমার নিজের e-commerce website Demo",
        )
        all_reply_text = "\n".join([
            result.get("reply") or "",
            *(result.get("extra_auto_replies") or []),
        ])

        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", result.get("reply") or "")
        self.assertIn("custom ও theme-based eCommerce website development service", all_reply_text)
        self.assertIn("কী ধরনের product বা business", all_reply_text)
        self.assertIn("relevant demo share", all_reply_text)
        self.assertNotIn("feature, pricing, demo বা process", all_reply_text)
        self.assertEqual(all_reply_text.count("?"), 1)

    def test_first_contact_price_keeps_intro_and_asks_product_count(self):
        result = app.process_sales_message(
            "price-intent-first-contact",
            "Hi, আমি চাই আমার নিজের e-commerce website. Price koto?",
        )
        all_reply_text = "\n".join([
            result.get("reply") or "",
            *(result.get("extra_auto_replies") or []),
        ])

        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", result.get("reply") or "")
        self.assertIn("আনুমানিক কতগুলো product থাকবে", all_reply_text)
        self.assertIn("exact price", all_reply_text)
        self.assertNotIn("feature, pricing, demo বা process", all_reply_text)
        self.assertEqual(all_reply_text.count("?"), 1)


if __name__ == "__main__":
    unittest.main()
