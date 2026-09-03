import unittest

from bot.sales.direct_question_answers import (
    build_question_answer_contract,
    detect_primary_question_topic,
)
from bot.sales.reply_guardrails import apply_reply_guardrails
from app import (
    _build_price_callback_reply,
    _build_price_discovery_reply,
    _build_support_contact_reply,
    _looks_like_support_contact_request,
)


class QuestionAnswerAlignmentTests(unittest.TestCase):
    def test_specific_topic_beats_generic_cost_word(self):
        self.assertEqual(
            detect_primary_question_topic(
                "Hosting cost sob ki apnader package e include thakbe?"
            ),
            "hosting",
        )

    def test_question_contract_keeps_exact_current_topic(self):
        contract = build_question_answer_contract(
            "Website kon technology diye build koren?"
        )

        self.assertIn("Primary topic: technology/tech stack", contract)
        self.assertIn("Exact current customer message", contract)
        self.assertIn("First sentence must directly answer", contract)

    def test_technology_question_blocks_price_answer(self):
        guarded, fixes = apply_reply_guardrails(
            "আমাদের package 849 টাকা/মাস থেকে শুরু।",
            user_message="Website kon technology diye build koren?",
            history=[],
            memory={},
        )

        self.assertNotIn("849", guarded)
        self.assertIn("technology/tech stack", guarded)
        self.assertIn("blocked_misaligned_technology_answer", fixes)

    def test_customization_question_blocks_demo_answer(self):
        guarded, fixes = apply_reply_guardrails(
            "আপনার category বললে relevant demo link পাঠাবো।",
            user_message="Design kototuku customize kora jabe?",
            history=[],
            memory={},
        )

        self.assertNotIn("demo link", guarded)
        self.assertIn("customization", guarded)
        self.assertIn("blocked_misaligned_customization_answer", fixes)

    def test_aligned_domain_answer_is_preserved(self):
        reply = "জি, আপনার existing domain connect করা যাবে।"
        guarded, fixes = apply_reply_guardrails(
            reply,
            user_message="Amar domain use korte parbo?",
            history=[],
            memory={},
        )

        self.assertEqual(guarded, reply)
        self.assertNotIn("blocked_misaligned_domain_answer", fixes)

    def test_aligned_payment_answer_is_preserved(self):
        reply = "Payment bKash বা Nagad-এর মাধ্যমে করা যাবে।"
        guarded, fixes = apply_reply_guardrails(
            reply,
            user_message="Payment kivabe korbo?",
            history=[],
            memory={},
        )

        self.assertEqual(guarded, reply)
        self.assertNotIn("blocked_misaligned_payment_answer", fixes)

    def test_aligned_pricing_answer_using_package_word_is_preserved(self):
        reply = "Basic package দিয়ে শুরু করতে পারবেন; exact amount product count অনুযায়ী বলছি।"
        guarded, fixes = apply_reply_guardrails(
            reply,
            user_message="Amar budget kom, kon price option hobe?",
            history=[],
            memory={},
        )

        self.assertEqual(guarded, reply)
        self.assertNotIn("blocked_misaligned_pricing_answer", fixes)

    def test_support_contact_request_gets_known_whatsapp_link(self):
        self.assertTrue(_looks_like_support_contact_request("Support team er number den"))
        self.assertEqual(
            _build_support_contact_reply(),
            "সাপোর্ট টিম:: https://wa.me/+8801886515578",
        )

    def test_payment_number_request_is_not_support_contact_without_support_word(self):
        self.assertFalse(_looks_like_support_contact_request("payment number den"))

    def test_price_callback_reply_never_shares_amount(self):
        for reply in [
            _build_price_callback_reply("price-policy-test", "price koto?"),
            _build_price_discovery_reply("price-policy-test-2"),
        ]:
            self.assertIn("offer", reply.lower())
            self.assertRegex(reply, r"(mobile number|contact number)")
            self.assertNotRegex(reply, r"(849|1490|2500|3990|10188|17880|30000|47880)")
            self.assertNotRegex(reply, r"\d+\s*(টাকা|taka|tk)")


if __name__ == "__main__":
    unittest.main()
