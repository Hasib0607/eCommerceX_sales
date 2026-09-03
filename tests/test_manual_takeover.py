import os
import tempfile
import unittest
from unittest.mock import patch

from bot import db
from bot.manual_takeover import (
    activate_manual_takeover,
    get_manual_takeover_state,
    is_manual_takeover_active,
    note_customer_message_during_takeover,
    release_expired_manual_takeovers,
)
from bot.outbound_dispatcher import (
    get_outbound_message_by_provider_id,
    get_recent_processing_bot_outbound,
    queue_outbound_message,
    update_outbound_status,
)
from bot.whatsapp_sender import dispatch_one_outbound
from bot.whatsapp_gateway_webhook import extract_whatsapp_gateway_notification


class ManualTakeoverTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "bot.db")
        self.patches = (
            patch.object(db, "DATABASE_BACKEND", "sqlite"),
            patch.object(db, "DATABASE_PATH", self.db_path),
        )
        for active_patch in self.patches:
            active_patch.start()
        db.init_db()

        with db.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO leads (
                    session_id, bot_type, status, last_user_message, last_bot_reply, whatsapp_gateway_tenant_id
                ) VALUES (?, 'sales', 'active', 'Customer question', '', '79')
                """,
                ("8801700000000",),
            )
            conn.commit()

    def tearDown(self):
        for active_patch in reversed(self.patches):
            active_patch.stop()
        self.temp_dir.cleanup()

    def test_host_message_activates_and_resets_two_hour_takeover(self):
        with patch("bot.manual_takeover.MANUAL_TAKEOVER_HOURS", 2):
            first = activate_manual_takeover(
                "8801700000000", "sales", "host-1", "I will handle this"
            )
            second = activate_manual_takeover(
                "8801700000000", "sales", "host-2", "Following up manually"
            )

        self.assertTrue(is_manual_takeover_active("8801700000000"))
        self.assertGreaterEqual(second["expires_at"], first["expires_at"])
        state = get_manual_takeover_state("8801700000000")
        self.assertEqual(state["last_manual_message_id"], "host-2")

        with db.get_connection() as conn:
            lead = conn.execute(
                "SELECT last_bot_reply FROM leads WHERE session_id = ?",
                ("8801700000000",),
            ).fetchone()
        self.assertEqual(lead["last_bot_reply"], "Following up manually")

    def test_expired_takeover_releases_automatically(self):
        activate_manual_takeover("8801700000000", "sales", "host-1", "Hello")
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE manual_takeovers SET expires_at = '2000-01-01 00:00:00'"
            )
            conn.commit()

        self.assertEqual(release_expired_manual_takeovers(), 1)
        self.assertFalse(is_manual_takeover_active("8801700000000"))
        self.assertFalse(get_manual_takeover_state("8801700000000")["is_active"])

    def test_customer_message_refreshes_host_response_window(self):
        with patch("bot.manual_takeover.MANUAL_TAKEOVER_HOURS", 2):
            takeover = activate_manual_takeover(
                "8801700000000", "sales", "host-1", "Hello"
            )
            refreshed = note_customer_message_during_takeover("8801700000000")

        self.assertIsNotNone(refreshed["last_customer_message_at"])
        self.assertGreaterEqual(refreshed["expires_at"], takeover["expires_at"])

    def test_provider_message_id_identifies_bot_outbound(self):
        outbound_id = queue_outbound_message(
            session_id="8801700000000",
            bot_type="sales",
            source_type="auto",
            message_type="text",
            message_text="Bot reply",
        )
        update_outbound_status(outbound_id, "sent", provider_message_id="bot-message-1")

        matched = get_outbound_message_by_provider_id("bot-message-1")
        self.assertEqual(matched["id"], outbound_id)
        self.assertEqual(matched["gateway_tenant_id"], "79")
        self.assertIsNone(get_outbound_message_by_provider_id("host-message-1"))

    def test_processing_bot_message_covers_webhook_response_race(self):
        outbound_id = queue_outbound_message(
            session_id="8801700000000",
            bot_type="sales",
            source_type="auto",
            message_type="text",
            message_text="Bot reply in flight",
        )
        update_outbound_status(outbound_id, "processing")

        matched = get_recent_processing_bot_outbound(
            "8801700000000", "Bot reply in flight"
        )
        self.assertEqual(matched["id"], outbound_id)
        self.assertIsNone(
            get_recent_processing_bot_outbound("8801700000000", "Manual host reply")
        )

    def test_dispatch_blocks_legacy_tenantless_outbound(self):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO outbound_messages (
                    session_id, bot_type, source_type, message_type, message_text, status
                ) VALUES (?, 'sales', 'manual', 'text', 'Tenantless legacy row', 'queued')
                """,
                ("8801700000000",),
            )
            outbound_id = cursor.lastrowid
            conn.commit()

        result = dispatch_one_outbound(outbound_id)

        self.assertFalse(result["success"])
        self.assertIn("gateway_tenant_id is required", result["error"])

    def test_nested_gateway_key_from_me_is_detected_as_manual_outbound(self):
        parsed = extract_whatsapp_gateway_notification({
            "event": "messages.upsert",
            "data": {
                "key": {
                    "remoteJid": "8801700000000@s.whatsapp.net",
                    "fromMe": True,
                    "id": "manual-message-1",
                },
                "message": {"conversation": "Manual answer"},
            },
        })

        self.assertTrue(parsed["is_from_me"])
        self.assertEqual(parsed["message_id"], "manual-message-1")
        self.assertEqual(parsed["text"], "Manual answer")

    def test_gateway_from_me_alias_is_detected_as_manual_outbound(self):
        parsed = extract_whatsapp_gateway_notification({
            "event": "whatsapp.message",
            "remoteJid": "8801700000000@s.whatsapp.net",
            "isFromMe": "true",
            "messageId": "manual-message-2",
            "text": "Another manual answer",
        })

        self.assertTrue(parsed["is_from_me"])


if __name__ == "__main__":
    unittest.main()
