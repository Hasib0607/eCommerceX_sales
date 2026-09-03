import re

from bot.utils import normalize_text


def classify_voice_transcript_quality(
    transcript: str,
    confidence=None,
    actionable_intent: bool = False,
) -> str:
    """Return unclear, partial, or clear without discarding an obvious intent."""
    text = normalize_text(transcript)
    if not text:
        return "unclear"

    lowered = text.lower()
    uncertain_markers = [
        "inaudible", "unclear", "not sure", "maybe", "possibly",
        "বোঝা যায়নি", "বুঝা যায়নি", "অস্পষ্ট", "ঠিক বুঝিনি",
    ]
    if any(marker in lowered for marker in uncertain_markers):
        return "unclear"

    try:
        score = float(confidence) if confidence not in ("", None) else None
    except (TypeError, ValueError):
        score = None

    cleaned = re.sub(r"[\W_]+", " ", text).strip()
    word_count = len([part for part in cleaned.split() if part.strip()])

    if score is not None and score < 0.62:
        return "unclear"
    if word_count <= 1:
        return "unclear"
    if actionable_intent and word_count >= 3:
        return "clear"
    if score is not None and score < 0.75:
        return "partial"
    if word_count <= 3:
        return "partial"
    if score is not None and score < 0.82 and word_count <= 8:
        return "partial"
    return "clear"
