import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from bot import db
from bot.sales_v2.customer_tracker import (
    customer_tracking_status,
    get_customer_state,
    record_customer_inbound_event,
    refresh_customer_tracking,
)
from bot.sales_v2.whatsapp_lists import handle_whatsapp_list_event
from bot.sales_v2.whatsapp_lists import sync_whatsapp_list_snapshot
from bot.app_settings import set_whatsapp_partial_paid_list_names


DHAKA = ZoneInfo("Asia/Dhaka")


class SalesV2CustomerTrackingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "tracking.db")
        self.backend_patch = patch.object(db, "DATABASE_BACKEND", "sqlite")
        self.path_patch = patch.object(db, "DATABASE_PATH", self.db_path)
        self.url_patch = patch.object(db, "DATABASE_URL", "")
        self.env_patch = patch.dict(os.environ, {"SALES_V2_SEMANTIC_SUMMARY_ENABLED": "0"})
        self.backend_patch.start()
        self.path_patch.start()
        self.url_patch.start()
        self.env_patch.start()
        db.init_db()

    def tearDown(self):
        self.env_patch.stop()
        self.url_patch.stop()
        self.path_patch.stop()
        self.backend_patch.stop()
        self.temp_dir.cleanup()

    def _create_lead(self, session_id="customer-1", chat_id="8801712345678@s.whatsapp.net"):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO leads (session_id, bot_type, status, whatsapp_remote_jid)
                VALUES (?, 'sales', 'new', ?)
                """,
                (session_id, chat_id),
            )
            conn.commit()

    def _set_legacy_summary(self, session_id, summary):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE leads SET chat_summary = ? WHERE session_id = ?",
                (summary, session_id),
            )
            conn.commit()

    def _add_user_messages(self, session_id, messages):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            for content, created_at in messages:
                cursor.execute(
                    """
                    INSERT INTO messages (bot_type, session_id, role, content, created_at)
                    VALUES ('sales', ?, 'user', ?, ?)
                    """,
                    (session_id, content, created_at),
                )
            conn.commit()

    def _membership_event(self, action, list_id, name):
        return handle_whatsapp_list_event({
            "event": "whatsapp.list_membership_updated",
            "action": action,
            "list": {"id": list_id, "name": name},
            "association": {
                "type": "label_jid",
                "chatId": "8801712345678@s.whatsapp.net",
                "messageId": None,
            },
        })

    def test_one_to_four_inbound_messages_remain_new(self):
        self._create_lead()
        self._add_user_messages("customer-1", [
            (f"message {index}", f"2026-06-22 0{index}:00:00")
            for index in range(1, 5)
        ])

        state = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 22, 12, 0, tzinfo=DHAKA),
        )

        self.assertEqual(state["user_type"], "new_customer")
        self.assertEqual(state["inbound_message_count"], 4)
        self.assertFalse(state["rolling_summary"])

    def test_fifth_inbound_message_makes_returning_and_creates_summary(self):
        self._create_lead()
        self._add_user_messages("customer-1", [
            (f"question {index}", f"2026-06-22 0{index}:00:00")
            for index in range(1, 6)
        ])

        state = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 22, 12, 0, tzinfo=DHAKA),
        )

        self.assertEqual(state["user_type"], "returning_unpaid_customer")
        self.assertEqual(state["classification_reason"], "inbound_message_threshold")
        self.assertIn("question 5", state["rolling_summary"])

    def test_raw_webhook_messages_count_even_when_history_is_batched(self):
        self._create_lead()
        for index in range(1, 6):
            record_customer_inbound_event(
                "customer-1",
                event_key=f"incoming:{index}",
                provider_message_id=f"message-{index}",
                content=f"fragment {index}",
            )
        self._add_user_messages("customer-1", [
            ("fragment 1 fragment 2 fragment 3 fragment 4 fragment 5", "2026-06-22 04:00:00")
        ])

        state = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 22, 12, 0, tzinfo=DHAKA),
        )

        self.assertEqual(state["inbound_message_count"], 5)
        self.assertEqual(state["user_type"], "returning_unpaid_customer")
        self.assertIn("fragment 5", state["rolling_summary"])

    def test_existing_legacy_summary_counts_as_returning(self):
        self._create_lead()
        self._set_legacy_summary("customer-1", "client asked package details earlier")

        state = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 22, 12, 0, tzinfo=DHAKA),
        )

        self.assertEqual(state["user_type"], "returning_unpaid_customer")
        self.assertEqual(state["classification_reason"], "rolling_summary_exists")
        self.assertIn("package details", state["rolling_summary"])

    def test_paid_list_has_priority_and_remove_reclassifies(self):
        self._create_lead()

        added = self._membership_event("add", "12", "Paid")
        self.assertEqual(added["customer_state"]["payment_state"], "paid")
        self.assertEqual(
            added["customer_state"]["user_type"],
            "partial_or_paid_customer",
        )

        self._membership_event("remove", "12", "Paid")
        state = get_customer_state("customer-1")
        self.assertEqual(state["payment_state"], "unpaid")
        self.assertEqual(state["user_type"], "new_customer")

    def test_paid_wins_when_paid_and_partial_lists_are_both_active(self):
        self._create_lead()
        partial = self._membership_event("add", "11", "Partial Paid")
        self.assertEqual(partial["customer_state"]["payment_state"], "partial_paid")
        self._membership_event("add", "12", "Paid")

        state = get_customer_state("customer-1")

        self.assertEqual(state["payment_state"], "paid")

    def test_dynamic_partial_paid_alias_is_used(self):
        self._create_lead()
        set_whatsapp_partial_paid_list_names("Adi Paid,Partial Paid")

        partial = self._membership_event("add", "21", "Adi Paid")

        self.assertEqual(partial["customer_state"]["payment_state"], "partial_paid")

    def test_list_rename_and_delete_reclassify_existing_members(self):
        self._create_lead()
        self._membership_event("add", "15", "Prospect")

        renamed = handle_whatsapp_list_event({
            "event": "whatsapp.list_updated",
            "action": "upsert",
            "list": {"id": "15", "name": "Paid", "color": 1, "deleted": False},
        })
        self.assertEqual(renamed["reclassified_sessions"], ["customer-1"])
        self.assertEqual(get_customer_state("customer-1")["payment_state"], "paid")

        deleted = handle_whatsapp_list_event({
            "event": "whatsapp.list_updated",
            "action": "delete",
            "list": {"id": "15", "name": "Paid", "deleted": True},
        })
        self.assertEqual(deleted["reclassified_sessions"], ["customer-1"])
        state = get_customer_state("customer-1")
        self.assertEqual(state["payment_state"], "unpaid")
        self.assertEqual(state["user_type"], "new_customer")

    def test_snapshot_sync_imports_existing_list_memberships(self):
        self._create_lead()

        result = sync_whatsapp_list_snapshot({
            "lists": [{"id": "12", "name": "Paid", "color": 1}],
            "memberships": [{
                "listId": "12",
                "listName": "Paid",
                "chatId": "8801712345678@s.whatsapp.net",
            }],
        })

        self.assertEqual(result["memberships_upserted"], 1)
        self.assertEqual(result["reclassified_count"], 1)
        state = get_customer_state("customer-1")
        self.assertEqual(state["payment_state"], "paid")

    def test_rolling_summary_replaces_previous_day_with_combined_summary(self):
        self._create_lead()
        self._add_user_messages("customer-1", [
            (f"day one {index}", f"2026-06-21 0{index}:00:00")
            for index in range(1, 6)
        ])
        day_one = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 21, 12, 0, tzinfo=DHAKA),
        )
        self.assertIn("day one 5", day_one["rolling_summary"])

        self._add_user_messages("customer-1", [("day two new detail", "2026-06-22 04:00:00")])
        day_two = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 22, 12, 0, tzinfo=DHAKA),
        )
        self.assertIn("day one 5", day_two["rolling_summary"])
        self.assertIn("day two new detail", day_two["rolling_summary"])
        self.assertEqual(day_two["summary_date"], "2026-06-22")

        self._add_user_messages("customer-1", [("day three latest", "2026-06-23 04:00:00")])
        day_three = refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 23, 12, 0, tzinfo=DHAKA),
        )
        self.assertIn("day two new detail", day_three["rolling_summary"])
        self.assertIn("day three latest", day_three["rolling_summary"])
        self.assertEqual(day_three["summary_date"], "2026-06-23")

        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) AS total FROM sales_v2_customer_state WHERE session_id = ?",
                ("customer-1",),
            )
            self.assertEqual(cursor.fetchone()["total"], 1)

    def test_tracking_status_is_saved_to_snapshot_table(self):
        self._create_lead()
        self._add_user_messages("customer-1", [
            (f"question {index}", f"2026-06-22 0{index}:00:00")
            for index in range(1, 6)
        ])
        for index in range(1, 6):
            record_customer_inbound_event(
                "customer-1",
                event_key=f"snapshot-incoming:{index}",
                provider_message_id=f"snapshot-message-{index}",
                content=f"question {index}",
            )
        refresh_customer_tracking(
            "customer-1",
            now=datetime(2026, 6, 22, 12, 0, tzinfo=DHAKA),
        )

        status = customer_tracking_status()

        self.assertEqual(status["tracked_customers"], 1)
        self.assertEqual(status["inbound_events"], 5)
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) AS total FROM sales_v2_tracking_status_snapshots")
            self.assertEqual(cursor.fetchone()["total"], 1)

    def test_tracking_status_restores_last_snapshot_when_live_tables_are_empty(self):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO sales_v2_tracking_status_snapshots (
                    active_lists, active_memberships, tracked_customers, inbound_events,
                    paid_list_names, partial_paid_list_names, semantic_summary_enabled,
                    recent_states_json, recent_events_json
                )
                VALUES (2, 4, 7, 11, '["paid"]', '["partial paid"]', 1, '[]', '[]')
                """
            )
            conn.commit()

        status = customer_tracking_status()

        self.assertTrue(status["restored_from_snapshot"])
        self.assertEqual(status["active_lists"], 2)
        self.assertEqual(status["active_memberships"], 4)
        self.assertEqual(status["tracked_customers"], 7)
        self.assertEqual(status["inbound_events"], 11)


if __name__ == "__main__":
    unittest.main()
