import unittest
from unittest.mock import patch

import app


class SalesGreetingContinuityTests(unittest.TestCase):
    def test_non_salam_ad_opener_initiates_salam(self):
        with patch("app._respectful_address", return_value="Ornob ভাইজান"):
            first, second = app._build_ad_default_website_opener_replies(
                "greeting-1",
                "Hi, আমি চাই আমার নিজের e-commerce website",
                {"roman": "Anik", "bangla": "অনিক"},
            )

        self.assertTrue(first.startswith("আসসালামু আলাইকুম Ornob ভাইজান"))
        self.assertNotIn("ওয়ালাইকুম", first)
        self.assertNotIn("Ornob", second)
        self.assertIn("custom ও theme-based eCommerce website development service", second)
        self.assertIn("monthly বা yearly subscription plan", second)
        self.assertEqual(second.count("?"), 1)

    def test_customer_salam_gets_walaikum_reply(self):
        with patch("app._respectful_address", return_value="Ornob ভাইজান"):
            first, _ = app._build_ad_default_website_opener_replies(
                "greeting-2",
                "Assalamualaikum, আমি website করতে চাই",
                {"roman": "Anik", "bangla": "অনিক"},
            )

        self.assertTrue(first.startswith("ওয়ালাইকুম আসসালাম Ornob ভাইজান"))

    def test_first_contact_demo_opener_asks_product_category(self):
        with patch("app._respectful_address", return_value="Shaifur ভাইজান"):
            first, second = app._build_ad_default_website_opener_replies(
                "demo-opener",
                "Hi, আমি চাই আমার নিজের e-commerce website Demo",
                {"roman": "Tamim", "bangla": "তামিম"},
            )

        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", first)
        self.assertIn("custom ও theme-based eCommerce website development service", second)
        self.assertIn("কী ধরনের product বা business", second)
        self.assertIn("relevant demo share", second)
        self.assertNotIn("feature, pricing, demo বা process", second)
        self.assertEqual(second.count("?"), 1)

    def test_first_contact_price_opener_asks_product_count(self):
        with patch("app._respectful_address", return_value="Shaifur ভাইজান"):
            first, second = app._build_ad_default_website_opener_replies(
                "price-opener",
                "Hi, আমি চাই আমার নিজের e-commerce website. Price koto?",
                {"roman": "Tamim", "bangla": "তামিম"},
            )

        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", first)
        self.assertIn("monthly বা yearly subscription plan", second)
        self.assertIn("আনুমানিক কতগুলো product থাকবে", second)
        self.assertIn("exact price", second)
        self.assertNotIn("feature, pricing, demo বা process", second)
        self.assertEqual(second.count("?"), 1)

    def test_new_business_answer_continues_without_greeting_or_name(self):
        answer = "Ekdom notun bhabe shuru korbo"
        status = app._infer_ultra_short_business_status(
            app._normalize_ultra_short_answer(answer),
            "আপনি already online-এ sell করছেন, নাকি নতুনভাবে শুরু করবেন?",
        )
        reply = app._build_ultra_short_business_status_reply("greeting-3", answer, status)

        self.assertEqual(status, "new")
        self.assertTrue(reply.startswith("দারুণ 🙂 তাহলে নতুনভাবে start করছেন"))
        self.assertNotIn("ওয়ালাইকুম", reply)
        self.assertNotIn("আসসালাম", reply)
        self.assertNotIn("Ornob", reply)
        self.assertNotIn("Sales Executive", reply)
        self.assertEqual(reply.count("?"), 1)

    def test_new_business_answer_resolves_even_before_auto_question_is_saved(self):
        reply, source = app._resolve_ultra_short_reply(
            "greeting-4",
            "Ekdom notun bhabe shuru korbo",
            [
                {
                    "role": "user",
                    "content": "Hi, আমি চাই আমার নিজের e-commerce website",
                },
                {
                    "role": "assistant",
                    "content": "আসসালামু আলাইকুম। আমি অনিক, Sales Executive।",
                },
            ],
            {},
        )

        self.assertEqual(source, "ultra_short_business_status")
        self.assertTrue(reply.startswith("দারুণ 🙂 তাহলে নতুনভাবে start করছেন"))

    def test_first_contact_guard_keeps_agent_intro(self):
        reply = "আসসালামু আলাইকুম Ornob ভাইজান 🙂 আমি অনিক (Anik), eBitans-এ Sales Executive হিসেবে কর্মরত আছি।"
        guarded, fixes = app.apply_reply_guardrails(
            reply,
            user_message="Hi, আমি চাই আমার নিজের e-commerce website",
            history=[{"role": "user", "content": "Hi, আমি চাই আমার নিজের e-commerce website"}],
            memory={},
        )

        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", guarded)
        self.assertNotIn("stripped_reintroduced_service_intro", fixes)

    def test_first_contact_with_second_bubble_does_not_append_sales_cta(self):
        self.assertFalse(
            app._should_append_sales_cta_for_reply("", ["service overview question"])
        )
        self.assertTrue(app._should_append_sales_cta_for_reply("", []))


if __name__ == "__main__":
    unittest.main()
