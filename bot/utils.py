import json
import os
import re
from typing import List


def ensure_json_file_exists(file_path: str) -> None:
    """
    Ensure the JSON file exists.
    If not, create it with an empty list.
    """
    folder = os.path.dirname(file_path)
    if folder and not os.path.exists(folder):
        os.makedirs(folder, exist_ok=True)

    if not os.path.exists(file_path):
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump([], f, ensure_ascii=False, indent=2)


def load_json_list(file_path: str) -> List[str]:
    """
    Load list content from a JSON file.
    If the file does not exist, create it first.
    """
    ensure_json_file_exists(file_path)

    with open(file_path, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
            if isinstance(data, list):
                return data
            return []
        except json.JSONDecodeError:
            return []


def save_json_list(file_path: str, data: List[str]) -> None:
    """
    Save list content to a JSON file safely.
    """
    ensure_json_file_exists(file_path)

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def normalize_text(text: str) -> str:
    """
    Normalize incoming text to avoid None/space issues.
    """
    return str(text or "").strip()


def normalize_whatsapp_text_formatting(text: str) -> str:
    """
    WhatsApp treats *word* as bold. Markdown-style **word** consumes one pair
    for bold and leaves stray asterisks visible; collapse **…** to *…* repeatedly.
    """
    s = str(text or "")
    if "**" not in s:
        return s
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\*\*(.+?)\*\*", r"*\1*", s, flags=re.DOTALL)
    return s


# Mathematical Sans-Serif Bold (plain string looks bold, no * delimiters).
_MATH_SANS_BOLD_CAP_A = 0x1D5D4
_MATH_SANS_BOLD_SM_A = 0x1D5EE
_MATH_SANS_BOLD_DIGIT_0 = 0x1D7EC

_WHATSAPP_BOLD_SEGMENT = re.compile(r"\*([^*\n]+)\*")


def _segment_contains_bengali_script(segment: str) -> bool:
    for ch in segment:
        if "\u0980" <= ch <= "\u09ff":
            return True
    return False


def _char_to_math_sans_bold(ch: str) -> str:
    o = ord(ch)
    if ord("A") <= o <= ord("Z"):
        return chr(_MATH_SANS_BOLD_CAP_A + (o - ord("A")))
    if ord("a") <= o <= ord("z"):
        return chr(_MATH_SANS_BOLD_SM_A + (o - ord("a")))
    if ord("0") <= o <= ord("9"):
        return chr(_MATH_SANS_BOLD_DIGIT_0 + (o - ord("0")))
    return ch


def _segment_to_unicode_sans_bold(segment: str) -> str:
    return "".join(_char_to_math_sans_bold(c) for c in segment)


def replace_whatsapp_asterisk_bold_with_unicode(text: str) -> str:
    """
    Turn WhatsApp *segment* markers into Mathematical Sans-Serif Bold for
    Latin letters and ASCII digits (asterisks removed). Segments that contain
    Bengali script keep a single *pair* so WhatsApp can still bold them (there
    is no Unicode “bold Bengali” in the payload without delimiters).
    """

    def repl(match: re.Match[str]) -> str:
        inner = match.group(1)
        if _segment_contains_bengali_script(inner):
            return f"*{inner}*"
        return _segment_to_unicode_sans_bold(inner)

    return _WHATSAPP_BOLD_SEGMENT.sub(repl, str(text or ""))


def format_whatsapp_outbound_message_text(text: str) -> str:
    """
    Outbound copy for WhatsApp: fix **…**, then drop *…* around Latin/ASCII
    digits by mapping those characters to Mathematical Sans-Serif Bold.
    Bengali inside a segment keeps one *pair* (WhatsApp bold; delimiters are
    usually not shown in the chat UI).
    """
    s = normalize_whatsapp_text_formatting(str(text or ""))
    return replace_whatsapp_asterisk_bold_with_unicode(s)


def truncate_text(text: str, max_length: int) -> str:
    """
    Hard limit text length to avoid abuse and unnecessary token cost.
    """
    if len(text) <= max_length:
        return text
    return text[:max_length]