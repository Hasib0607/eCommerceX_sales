import unittest

import app

from bot.sales.overview_reply import (
    build_ebitans_overview_reply,
    build_service_intent_correction_reply,
    looks_like_ebitans_overview_request,
    looks_like_generic_service_info_request,
    looks_like_payment_topic_denial,
)
from bot.sales.reply_guardrails import apply_reply_guardrails
from bot.sales.direct_question_answers import looks_like_package_hosting_inclusion_question
from bot.sales.conversion import maybe_append_sales_cta


class EbitansOverviewTests(unittest.TestCase):
    def test_bangla_details_request_is_detected(self):
        self.assertTrue(
            looks_like_ebitans_overview_request("eBitans সম্পর্কে বিস্তারিত জানতে চাই?")
        )

    def test_romanized_apnara_service_request_is_detected(self):
        self.assertTrue(looks_like_ebitans_overview_request("Vai apnara ki service den?"))

    def test_generic_ad_information_request_is_service_info(self):
        self.assertTrue(
            looks_like_generic_service_info_request("Hello! Can I get more info on this?")
        )

    def test_payment_topic_denial_gets_service_recovery(self):
        message = "Ami ki payment er kotha kothao bolsi?"
        self.assertTrue(looks_like_payment_topic_denial(message))

        reply = build_service_intent_correction_reply(address="HASIB ভাইজান")
        self.assertIn("দুঃখিত HASIB ভাইজান", reply)
        self.assertIn("আগের replyটা আপনার প্রশ্নের সঙ্গে মেলেনি", reply)
        self.assertIn("eCommerce website", reply)
        self.assertIn("payment gateway", reply)
        self.assertEqual(reply.count("?"), 1)

    def test_overview_is_concrete_and_asks_one_discovery_question(self):
        reply = build_ebitans_overview_reply(address="Tawheed ভাইজান")

        self.assertIn("অবশ্যই Tawheed ভাইজান", reply)
        self.assertIn("coding ছাড়াই", reply)
        self.assertIn("payment gateway", reply)
        self.assertIn("courier integration", reply)
        self.assertIn("cloud hosting", reply)
        self.assertEqual(reply.count("?"), 1)
        self.assertNotIn("কোন part", reply)
        self.assertNotIn("eBitans AI-এর জন্য", reply)

    def test_known_business_does_not_repeat_discovery_question(self):
        reply = build_ebitans_overview_reply(
            address="Tawheed ভাইজান",
            business_type="fashion",
        )
        self.assertNotIn("কী ধরনের product", reply)
        self.assertEqual(reply.count("?"), 0)

    def test_guardrails_preserve_coding_without_overview(self):
        reply = build_ebitans_overview_reply(address="Tawheed ভাইজান")
        guarded, fixes = apply_reply_guardrails(
            reply,
            user_message="eBitans সম্পর্কে বিস্তারিত জানতে চাই?",
            history=[],
            memory={},
        )

        self.assertIn("coding ছাড়াই", guarded)
        self.assertIn("payment gateway", guarded)
        self.assertIn("কী ধরনের product", guarded)
        self.assertEqual(guarded.count("?"), 1)
        self.assertNotIn("mode_drift_explain_trimmed", fixes)

    def test_known_fact_guard_keeps_declarative_feature_summary(self):
        reply = build_ebitans_overview_reply(address="Tawheed ভাইজান")
        guarded = app.guard_reply_against_known_memory(
            reply,
            {"payment_gateway_needed": True},
            user_message="eBitans সম্পর্কে বিস্তারিত জানতে চাই?",
            bot_type="sales",
        )

        self.assertIn("payment gateway", guarded)
        self.assertIn("courier integration", guarded)
        self.assertIn("cloud hosting", guarded)
        self.assertEqual(guarded.count("?"), 1)

    def test_stale_sales_stage_cannot_add_offer_to_service_info_request(self):
        reply = "আমরা custom ও theme-based eCommerce website development service দিই।"
        guarded, cta_type = maybe_append_sales_cta(
            reply,
            {
                "sales_stage": "price_discussed",
                "next_best_action": "push_yearly_offer_or_payment_step",
                "lead_score": 70,
            },
            history=[],
            session_id="stale-offer-guard",
            user_message="Hello! Can I get more info on this?",
        )

        self.assertEqual(guarded, reply)
        self.assertEqual(cta_type, "")
        self.assertNotIn("special offer", guarded)

    def test_hosting_cost_question_is_detected_regardless_of_word_order(self):
        self.assertTrue(
            looks_like_package_hosting_inclusion_question(
                "Hosting cost sob ki apnader package e include thakbe?"
            )
        )
        self.assertTrue(
            looks_like_package_hosting_inclusion_question(
                "Apnader package er moddhe cloud hosting included ache?"
            )
        )

    def test_hosting_question_cannot_be_replaced_by_generic_price_reply(self):
        guarded, fixes = apply_reply_guardrails(
            "আমাদের plan শুরু হয় 849 টাকা/মাস থেকে।",
            user_message="Hosting cost sob ki apnader package e include thakbe?",
            history=[],
            memory={},
        )

        self.assertIn("সব subscription package-এর মধ্যেই cloud hosting included", guarded)
        self.assertIn("আলাদা hosting cost", guarded)
        self.assertNotIn("849", guarded)
        self.assertIn("aligned_package_hosting_inclusion_answer", fixes)

    def test_sales_router_answers_hosting_inclusion_directly(self):
        self.assertTrue(
            app._looks_like_package_domain_hosting_question(
                "Hosting cost sob ki apnader package e include thakbe?"
            )
        )
        reply = app._build_package_domain_hosting_reply(
            "hosting-inclusion-test",
            "Hosting cost sob ki apnader package e include thakbe?",
        )

        self.assertIn("cloud hosting included", reply)
        self.assertNotIn("849", reply)


if __name__ == "__main__":
    unittest.main()
