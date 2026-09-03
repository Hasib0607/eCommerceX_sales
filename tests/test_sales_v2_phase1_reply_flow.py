import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from bot import db
from bot.sales_v2.phase1_analysis import Phase1TurnAnalysis
from bot.sales_v2.phase1_reply import sanitize_phase1_reply
from bot.sales_v2.phase1_validators import validate_phase1_reply
from bot.sales_v2.dispatcher import dispatch_sales_message
from bot.config import ECOMMERCEX_PRICING_URL
from bot.sales_v2.orchestrator import is_sales_v2_ready, process_sales_v2_message


class SalesV2Phase1ReplyFlowTests(unittest.TestCase):
    PRICE_AMOUNTS = ("849", "1490", "2500", "3990", "10188", "17880", "30000", "47880")

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "phase1.db")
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

    def _create_lead(self, session_id="phase1-customer", chat_summary=None):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO leads (session_id, bot_type, status, chat_summary)
                VALUES (?, 'sales', 'new', ?)
                """,
                (session_id, chat_summary),
            )
            conn.commit()

    def test_phase1_v2_is_ready(self):
        self.assertTrue(is_sales_v2_ready())

    def test_new_customer_intro_reply_is_saved(self):
        self._create_lead()

        result = process_sales_v2_message("phase1-customer", "hello vai")

        self.assertTrue(result["success"])
        self.assertEqual(result["sales_v2"]["topic"], "intro")
        self.assertEqual(
            result["reply"],
            "আসসালামু আলাইকুম ভাইজান 🙂 আমি আদি (Adi), eCommerceX-এ Sales Executive হিসেবে কর্মরত আছি।",
        )
        self.assertEqual(result["customer_tracking"]["user_type"], "new_customer")
        self.assertTrue(result["assistant_message_id"])

        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT role, content, reply_source FROM messages WHERE session_id = ? ORDER BY id",
                ("phase1-customer",),
            )
            rows = cursor.fetchall()

        self.assertEqual([row["role"] for row in rows], ["user", "assistant"])
        self.assertEqual(rows[1]["reply_source"], "sales_v2_phase1:intro")

    def test_package_pricing_recommends_from_full_sentence_product_count(self):
        self._create_lead("price-customer")

        result = process_sales_v2_message(
            "price-customer",
            "amar website e around 120 product thakbe, kon package nibo and koto price?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "package_pricing")
        self.assertEqual(result["sales_v2"]["analysis"]["sku_count"], 120)
        self.assertIn("আদি (Adi)", result["reply"])
        self.assertEqual(len(result["extra_auto_replies"]), 2)
        self.assertIn("Standard", result["extra_auto_replies"][0])
        self.assertIn(ECOMMERCEX_PRICING_URL, result["extra_auto_replies"][0])
        self.assertIn("special offer", result["extra_auto_replies"][1].lower())

    def test_direct_service_question_gets_service_details(self):
        self._create_lead("service-customer")

        result = process_sales_v2_message(
            "service-customer",
            "apnader website service e ki ki include thake?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "service_details")
        self.assertEqual(len(result["extra_auto_replies"]), 1)
        self.assertIn("custom", result["extra_auto_replies"][0].lower())
        self.assertIn("theme-based", result["extra_auto_replies"][0])
        self.assertIn("monthly", result["extra_auto_replies"][0].lower())
        self.assertIn("yearly", result["extra_auto_replies"][0].lower())
        self.assertRegex(result["extra_auto_replies"][0].lower(), r"one-time|এককালীন")

    def test_full_context_prevents_single_price_word_misroute(self):
        self._create_lead("price-negated-service-customer")

        result = process_sales_v2_message(
            "price-negated-service-customer",
            "price chara age apnader service details ta bolen, ki dhoroner website koren?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "service_details")
        self.assertNotIn("849", result["extra_auto_replies"][0])
        self.assertIn("theme-based", result["extra_auto_replies"][0])

    def test_full_context_uses_actual_intent_when_demo_is_negated(self):
        self._create_lead("demo-negated-price-customer")

        result = process_sales_v2_message(
            "demo-negated-price-customer",
            "demo lagbe na ekhon, package price ta age bolen",
        )

        self.assertEqual(result["sales_v2"]["topic"], "package_pricing")
        self.assertIn(ECOMMERCEX_PRICING_URL, result["extra_auto_replies"][0])
        self.assertIn("special offer", result["extra_auto_replies"][1].lower())

    def test_long_message_with_one_weak_signal_asks_clarification(self):
        self._create_lead("weak-signal-customer")

        result = process_sales_v2_message(
            "weak-signal-customer",
            "ami kalke apnader ekta post dekhlam and eta niye ektu kotha bolte chai",
        )

        self.assertEqual(result["sales_v2"]["topic"], "clarification")
        self.assertIn("উত্তর দিতে পারছি না", result["extra_auto_replies"][0])

    def test_pricing_without_product_count_asks_for_product_quantity(self):
        self._create_lead("unknown-price-customer")

        result = process_sales_v2_message("unknown-price-customer", "price ta bolben?")

        self.assertEqual(result["sales_v2"]["topic"], "package_pricing")
        self.assertEqual(len(result["extra_auto_replies"]), 2)
        self.assertIn(ECOMMERCEX_PRICING_URL, result["extra_auto_replies"][0])
        self.assertIn("special offer", result["extra_auto_replies"][1].lower())

    def test_theme_demo_reply_shares_real_links_and_customization_note(self):
        self._create_lead("demo-customer")

        result = process_sales_v2_message(
            "demo-customer",
            "fashion website er kono demo ba template dekhte parbo?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "theme_demo")
        self.assertEqual(len(result["extra_auto_replies"]), 1)
        self.assertIn("https://", result["extra_auto_replies"][0])
        self.assertIn("customize", result["extra_auto_replies"][0].lower())

    def test_monthly_yearly_question_returns_canonical_price_list(self):
        self._create_lead("monthly-yearly-customer")

        result = process_sales_v2_message(
            "monthly-yearly-customer",
            "monthly yearly package price gulo bolben?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "package_pricing")
        self.assertTrue(result["sales_v2"]["analysis"]["asks_monthly_yearly"])
        self.assertIn("monthly", result["extra_auto_replies"][0].lower())
        self.assertIn("yearly", result["extra_auto_replies"][0].lower())
        self.assertIn(ECOMMERCEX_PRICING_URL, result["extra_auto_replies"][0])

    def test_customization_question_is_not_demo_only(self):
        self._create_lead("customization-customer")

        result = process_sales_v2_message(
            "customization-customer",
            "website er design ki amar brand er moto customize kora jabe?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "service_details")
        self.assertTrue(result["sales_v2"]["analysis"]["asks_customization"])
        self.assertIn("customize", result["extra_auto_replies"][0].lower())
        self.assertNotIn("https://", result["extra_auto_replies"][0])

    def test_live_client_request_shares_allowed_links(self):
        self._create_lead("live-client-customer")

        result = process_sales_v2_message(
            "live-client-customer",
            "apnader live client site ba real website example ache?",
        )

        self.assertEqual(result["sales_v2"]["topic"], "theme_demo")
        self.assertTrue(result["sales_v2"]["analysis"]["asks_live_client"])
        self.assertIn("live client", result["extra_auto_replies"][0].lower())
        self.assertFalse(validate_phase1_reply(
            result["extra_auto_replies"][0],
            Phase1TurnAnalysis(topic="theme_demo", confidence=0.9, reason="test", asks_live_client=True),
        ))

    def test_low_confidence_message_gets_one_clarification_question(self):
        self._create_lead("unclear-customer")

        result = process_sales_v2_message("unclear-customer", "hmm oita ki")

        self.assertEqual(result["sales_v2"]["topic"], "clarification")
        self.assertLess(result["sales_v2"]["analysis"]["confidence"], 0.5)
        self.assertIn("উত্তর দিতে পারছি না", result["extra_auto_replies"][0])

    def test_default_ad_message_gets_exact_intro_and_business_status_followup_only(self):
        self._create_lead("ad-default-customer")

        result = process_sales_v2_message(
            "ad-default-customer",
            "Hello! Can I get more info on this?",
        )

        self.assertEqual(
            result["reply"],
            "আসসালামু আলাইকুম ভাইজান 🙂 আমি আদি (Adi), eCommerceX-এ Sales Executive হিসেবে কর্মরত আছি।",
        )
        self.assertEqual(result["extra_auto_replies"], [
            "আপনার business online নাকি offline, এবং কী ধরনের service প্রয়োজন, তা জানালে আমরা আপনার জন্য suitable plan বা solution সাজেস্ট করতে পারব।"
        ])

    def test_consolidated_first_contact_keeps_short_bubbles_joined_for_batch_mode(self):
        self._create_lead("batch-customer")

        result = process_sales_v2_message(
            "batch-customer",
            "price ta bolben?",
            consolidate_extra_auto_replies=True,
        )

        self.assertEqual(result["extra_auto_replies"], [])
        self.assertIn("আদি (Adi)", result["reply"])
        self.assertIn(ECOMMERCEX_PRICING_URL, result["reply"])
        self.assertIn("special offer", result["reply"].lower())

    def test_first_contact_sales_agent_name_rotates_and_sticks_per_session(self):
        self._create_lead("agent-one")
        self._create_lead("agent-two")

        first = process_sales_v2_message("agent-one", "Hello! Can I get more info on this?")
        second = process_sales_v2_message("agent-two", "Hello! Can I get more info on this?")
        first_again = process_sales_v2_message("agent-one", "price ta bolben?")

        self.assertIn("আদি (Adi)", first["reply"])
        self.assertIn("রিয়াদ (Riyad)", second["reply"])
        self.assertNotIn("Sales Executive", first_again["reply"])

    def test_validator_rewrites_unsupported_price_url_and_payment_cta(self):
        analysis = Phase1TurnAnalysis(topic="package_pricing", confidence=0.9, reason="test")

        unsafe = "Basic package 9999 টাকা. Payment korte bkash korun https://fake.example.com"
        sanitized = sanitize_phase1_reply(unsafe, analysis)

        self.assertIn(ECOMMERCEX_PRICING_URL, sanitized)
        self.assertNotIn("bkash", sanitized.lower())
        self.assertNotIn("fake.example.com", sanitized)

    @patch("bot.sales_v2.dispatcher.get_sales_reply_engine", return_value="v2")
    def test_v2_falls_back_to_legacy_for_returning_customer(self, _engine):
        self._create_lead("returning-customer", chat_summary="Asked about price yesterday")
        legacy = Mock(return_value={"reply": "legacy reply"})

        result = dispatch_sales_message(
            "returning-customer",
            "ajke price ta abar bolen",
            legacy_handler=legacy,
        )

        self.assertEqual(result["reply_engine_requested"], "v2")
        self.assertEqual(result["reply_engine"], "legacy")
        self.assertIn("phase1_only_new_customer", result["reply_engine_fallback_reason"])
        legacy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
