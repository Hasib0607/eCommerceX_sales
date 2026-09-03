import unittest

import app
from bot.sales.reply_guardrails import apply_reply_guardrails


class ConfusionRecoveryTests(unittest.TestCase):
    def test_romanized_bujhlam_na_is_detected(self):
        self.assertTrue(app._looks_like_confusion_message("Ami ashole bujhlam na"))

    def test_certificate_confusion_continues_without_reintroducing_people(self):
        reply = app._build_confusion_recovery_reply(
            {},
            last_bot_reply="DBID certificate reference - চাইলে explain করতে পারি।",
        )

        self.assertIn("সহজ করে বলি", reply)
        self.assertIn("registration/verification documents", reply)
        self.assertNotIn("ওয়ালাইকুম", reply)
        self.assertNotIn("Sales Executive", reply)
        self.assertNotIn("Hasib", reply)
        self.assertNotIn("Riyad", reply)
        self.assertEqual(reply.count("?"), 1)

    def test_generic_confusion_reexplains_instead_of_meta_suggestion(self):
        reply = app._build_confusion_recovery_reply({}, last_bot_reply="")

        self.assertIn("সহজ করে বলি", reply)
        self.assertIn("eCommerce website setup", reply)
        self.assertNotIn("বললে", reply)
        self.assertNotIn("সাজেস্ট করব", reply)
        self.assertEqual(reply.count("?"), 1)

    def test_setup_confusion_names_the_missing_context(self):
        reply = app._build_confusion_recovery_reply(
            {},
            last_bot_reply="বললে আমি সেই অনুযায়ী কোন সেটআপটা বেশি কাজের হবে সাজেস্ট করব",
        )

        self.assertIn("business-এর ধরন", reply)
        self.assertIn("product/service", reply)
        self.assertNotIn("সাজেস্ট করব", reply)
        self.assertEqual(reply.count("?"), 1)

    def test_mid_conversation_guard_strips_greeting_and_self_intro(self):
        generated = (
            "ওয়ালাইকুম আসসালাম 🙂 আমি রিয়াদ (Riyad), eBitans-এ Sales Executive হিসেবে কাজ করি। "
            "সহজ করে বলছি: eBitans দিয়ে online shop manage করা যায়।"
        )
        guarded, fixes = apply_reply_guardrails(
            generated,
            user_message="Ami ashole bujhlam na",
            history=[
                {"role": "user", "content": "service ki?"},
                {"role": "assistant", "content": "আগের explanation"},
            ],
            memory={"sales_stage": "exploring"},
        )

        self.assertNotIn("ওয়ালাইকুম", guarded)
        self.assertNotIn("Sales Executive", guarded)
        self.assertNotIn("Riyad", guarded)
        self.assertIn("সহজ করে বলছি", guarded)
        self.assertIn("stripped_mid_conversation_greeting", fixes)
        self.assertIn("stripped_reintroduced_service_intro", fixes)


if __name__ == "__main__":
    unittest.main()
