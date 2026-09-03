import os
import tempfile
import unittest
from unittest.mock import patch

from bot import db
from bot.sales_v2.orchestrator import process_sales_v2_message
from bot.config import ECOMMERCEX_ADMIN_INTRO_VIDEO_URL, ECOMMERCEX_PRICING_URL, ECOMMERCEX_WEBSITE_URL


class SalesAssistantFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "assistant.db")
        self.patches = [
            patch.object(db, "DATABASE_BACKEND", "sqlite"),
            patch.object(db, "DATABASE_PATH", self.db_path),
            patch.object(db, "DATABASE_URL", ""),
            patch.dict(
                os.environ,
                {
                    "SALES_V2_OPENAI_ENABLED": "0",
                    "SALES_V2_SEMANTIC_SUMMARY_ENABLED": "0",
                },
            ),
        ]
        for item in self.patches:
            item.start()
        db.init_db()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp_dir.cleanup()

    def _create_lead(self, session_id="assistant-customer"):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO leads (session_id, bot_type, status)
                VALUES (?, 'sales', 'new')
                """,
                (session_id,),
            )
            conn.commit()

    def test_first_contact_greeting_and_self_intro(self):
        self._create_lead()
        result = process_sales_v2_message("assistant-customer", "hello vai")
        self.assertIn("আসসালামু আলাইকুম", result["reply"])
        self.assertIn("Sales Executive", result["reply"])
        self.assertIn("eCommerceX", result["reply"])

    def _seed_history(self, session_id: str):
        with db.get_connection() as conn:
            conn.execute(
                "INSERT INTO messages (session_id, bot_type, role, content) VALUES (?, 'sales', 'user', 'hi')",
                (session_id,),
            )
            conn.execute(
                "INSERT INTO messages (session_id, bot_type, role, content, reply_source) VALUES (?, 'sales', 'assistant', 'intro', 'sales_v2_phase1:intro')",
                (session_id,),
            )
            conn.commit()

    def test_about_question_shares_website_link(self):
        self._create_lead("about-customer")
        self._seed_history("about-customer")

        result = process_sales_v2_message(
            "about-customer",
            "eCommerceX somporke ektu bolben?",
        )
        self.assertIn(ECOMMERCEX_WEBSITE_URL, result["reply"])

    def test_features_question_shares_admin_intro_video(self):
        self._create_lead("features-customer")
        self._seed_history("features-customer")

        result = process_sales_v2_message(
            "features-customer",
            "apnader feature ki ki?",
        )
        self.assertIn(ECOMMERCEX_ADMIN_INTRO_VIDEO_URL, result["reply"])

    def test_price_question_shares_pricing_link_and_offer_followup(self):
        self._create_lead("price-customer")
        result = process_sales_v2_message("price-customer", "price ta bolben?")
        self.assertEqual(len(result["extra_auto_replies"]), 2)
        self.assertIn(ECOMMERCEX_PRICING_URL, result["extra_auto_replies"][0])
        self.assertIn("special offer", result["extra_auto_replies"][1].lower())

        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT reason, note, scheduled_for
                FROM followup_plans
                WHERE session_id = ? AND reason = 'price_sensitive_followup'
                """,
                ("price-customer",),
            )
            row = cursor.fetchone()
        self.assertIsNotNone(row)
        self.assertIn("price_asked_no_reply_2h", row["note"])

    def test_unknown_question_is_logged_to_learning_center(self):
        self._create_lead("unknown-customer")
        self._seed_history("unknown-customer")

        result = process_sales_v2_message("unknown-customer", "hmm oita ki")
        self.assertIn("উত্তর দিতে পারছি না", result["reply"])
        self.assertEqual(result["learning_gap_reason"], "explicit_unknown_reply")
        self.assertIsNotNone(result["learning_question_id"])


if __name__ == "__main__":
    unittest.main()
