import unittest
from unittest.mock import patch

from bot.sales.trust_reassurance import (
    infer_sales_proof_need,
    maybe_send_sales_trust_reassurance_followup,
)


class TrustReassuranceGatingTests(unittest.TestCase):
    def test_payment_denial_is_not_treated_as_payment_or_trust_interest(self):
        message = "Ami ki payment er kotha kothao bolsi?"
        proof_need = infer_sales_proof_need(
            message,
            memory={"last_intent": "payment", "last_objection": "trust"},
        )

        self.assertEqual(proof_need["objection_type"], "")
        self.assertEqual(proof_need["feature_tag"], "")
        self.assertEqual(proof_need["preferred_types"], [])

    def test_stale_payment_memory_cannot_trigger_unsolicited_trust_media(self):
        result = maybe_send_sales_trust_reassurance_followup(
            session_id="trust-gate-1",
            user_message="Ami ki payment er kotha kothao bolsi?",
            primary_reply_text="দুঃখিত, আগের replyটা ভুল ছিল।",
            memory={
                "last_intent": "payment",
                "last_objection": "trust",
                "intent_signals": "payment,trust_proof",
            },
        )

        self.assertFalse(result["sent"])
        self.assertEqual(result["reason"], "no_explicit_trust_request")

    def test_plain_payment_word_does_not_trigger_trust_followup(self):
        result = maybe_send_sales_trust_reassurance_followup(
            session_id="trust-gate-2",
            user_message="payment kivabe korbo?",
            primary_reply_text="Payment process বলছি।",
            memory={"last_intent": "payment"},
        )

        self.assertFalse(result["sent"])
        self.assertEqual(result["reason"], "no_explicit_trust_request")

    def test_explicit_trade_license_request_sends_at_most_one_image(self):
        with (
            patch("bot.sales.trust_reassurance.get_sales_history_records", return_value=[]),
            patch("bot.sales.trust_reassurance.append_sales_history_message"),
            patch("bot.sales.trust_reassurance.queue_outbound_message", side_effect=[1, 2]),
            patch(
                "bot.sales.trust_reassurance.dispatch_one_outbound",
                return_value={"success": True},
            ),
        ):
            result = maybe_send_sales_trust_reassurance_followup(
                session_id="trust-gate-3",
                user_message="আপনাদের trade license certificate দেখাতে পারবেন?",
                primary_reply_text="অবশ্যই।",
                memory={},
            )

        self.assertTrue(result["sent"])
        self.assertEqual([item["type"] for item in result["items"]], ["text", "image"])
        self.assertEqual(result["items"][1]["title"], "Trade License")


if __name__ == "__main__":
    unittest.main()
