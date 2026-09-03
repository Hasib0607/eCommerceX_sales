import unittest
from datetime import datetime

from bot.auto_rules import detect_promised_payment_at
from bot.voice_transcript import classify_voice_transcript_quality


class VoiceTranscriptTests(unittest.TestCase):
    def test_actionable_busy_intent_bypasses_partial_confirmation(self):
        transcript = "আমি এখন busy আছি কয়েকদিন পর start করব"
        self.assertEqual(
            classify_voice_transcript_quality(
                transcript,
                confidence=0.68,
                actionable_intent=True,
            ),
            "clear",
        )

    def test_low_confidence_stays_unclear_even_with_actionable_flag(self):
        self.assertEqual(
            classify_voice_transcript_quality(
                "আমি এখন busy আছি কয়েকদিন পর start করব",
                confidence=0.40,
                actionable_intent=True,
            ),
            "unclear",
        )

    def test_non_actionable_medium_confidence_still_requests_confirmation(self):
        self.assertEqual(
            classify_voice_transcript_quality(
                "প্যাকেজ সম্পর্কে একটু জানতে চাই",
                confidence=0.68,
                actionable_intent=False,
            ),
            "partial",
        )

    def test_relative_days_are_parsed_for_followup(self):
        before = datetime.now()
        parsed = detect_promised_payment_at("৩ দিন পরে যোগাযোগ করবেন")
        self.assertIsNotNone(parsed)
        self.assertIn((parsed.date() - before.date()).days, {2, 3})
        self.assertEqual((parsed.hour, parsed.minute), (10, 0))


if __name__ == "__main__":
    unittest.main()
