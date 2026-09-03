import unittest
from unittest.mock import patch

from bot.sales.agent_persona import (
    build_sales_agent_persona_context,
    build_sales_agent_self_intro,
)
from bot.sales.conversation_flow import (
    build_suggested_customer_honorific_form,
    extract_personal_name_from_push_name,
)
from bot.gender_hint import infer_gender_from_whatsapp_push_name


class SalesIdentityAndNameTests(unittest.TestCase):
    def test_sales_intro_uses_employee_wording(self):
        persona = {"roman": "Tamanna", "bangla": "তামান্না"}
        intro = build_sales_agent_self_intro(persona)
        context = build_sales_agent_persona_context(persona)

        self.assertEqual(
            intro,
            "আমি তামান্না (Tamanna), eBitans-এ Sales Executive হিসেবে কর্মরত আছি।",
        )
        self.assertNotIn("eBitans-এর পক্ষ থেকে", intro)
        self.assertIn("Sales Executive হিসেবে কর্মরত আছি", context)

    def test_common_prefixes_are_removed_from_customer_name(self):
        cases = {
            "Md.Reazul": "Reazul",
            "Md. Reazul Islam": "Reazul",
            "Mohammad Reazul Islam": "Reazul",
            "Mr. Reazul Ahmed": "Reazul",
            "Dr Md Reazul": "Reazul",
            "মোঃ রিয়াজুল ইসলাম": "রিয়াজুল",
            "মোহাম্মদ রিয়াজুল ইসলাম": "রিয়াজুল",
        }
        for raw_name, expected in cases.items():
            with self.subTest(raw_name=raw_name):
                self.assertEqual(extract_personal_name_from_push_name(raw_name), expected)

    def test_full_name_uses_only_first_natural_given_name(self):
        self.assertEqual(
            extract_personal_name_from_push_name("Reazul Karim Chowdhury"),
            "Reazul",
        )

    def test_md_reazul_is_addressed_as_reazul_only(self):
        with (
            patch("bot.sales.conversation_flow.get_active_lead_memory", return_value={}),
            patch(
                "bot.sales.conversation_flow.get_lead_by_session",
                return_value={"whatsapp_push_name": "Md.Reazul"},
            ),
        ):
            self.assertEqual(
                build_suggested_customer_honorific_form("session-1"),
                "Reazul ভাইজান",
            )

    def test_tawheed_is_addressed_with_male_honorific(self):
        self.assertEqual(infer_gender_from_whatsapp_push_name("Tawheed"), "male")
        with (
            patch("bot.sales.conversation_flow.get_active_lead_memory", return_value={}),
            patch(
                "bot.sales.conversation_flow.get_lead_by_session",
                return_value={"whatsapp_push_name": "Tawheed"},
            ),
        ):
            self.assertEqual(
                build_suggested_customer_honorific_form("session-2"),
                "Tawheed ভাইজান",
            )


if __name__ == "__main__":
    unittest.main()
