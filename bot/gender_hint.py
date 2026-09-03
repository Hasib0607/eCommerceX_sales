"""
Heuristic gender hints for respectful Bangla address (আপু / ভাইজান).
Uses weighted signals; stays neutral when ambiguous or low confidence.
"""
from __future__ import annotations

import re
from typing import Literal

from bot.utils import normalize_text

GenderHint = Literal["", "male", "female"]

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# First-token romanized names common on BD WhatsApp (lowercase); conservative sets.
COMMON_ROMAN_FEMALE_FIRST_NAMES: frozenset[str] = frozenset({
    # Original
    "hasina", "rumana", "karima", "kabita", "nasrin", "shamima", "farhana", "sharmin",
    "nadia", "nishat", "arifa", "bushra", "disha", "esha", "farida", "humira", "jesmin",
    "khadiza", "lamisa", "maliha", "nabila", "nafisa", "nazia", "nilufa", "nilufar", "poly",
    "ritu", "rumki", "safiya", "salma", "samia", "sarah", "shefa", "shilpi", "shumi",
    "sumona", "sumi", "tania", "taniya", "tasnia", "tasnim", "yasmin", "zakia", "zarin",
    "afroza", "orni", "ishrat", "sabrina", "mehzabin", "humaira", "saniya", "somaiya",
    "sumaiya", "aysha", "ayesha", "aisha", "fatema", "fatima", "tamanna", "nusrat",
    "deepa", "dipa",
    # Extended BD female names
    "riya", "tanha", "mitu", "puja", "asha", "luna", "muna", "rupa", "hena", "lina",
    "rina", "mina", "bina", "tina", "dina", "nina", "sadia", "saima", "saira", "sana",
    "sanjida", "santa", "sara", "sathi", "shanta", "shova", "sikha", "sima", "simi",
    "sinthia", "sipra", "sneha", "soma", "sonali", "subarna", "sufia", "sufiya", "suha",
    "sujata", "suraiya", "surma", "swapna", "tama", "tanima", "tasfi", "taslima",
    "tasmia", "tuba", "tumpa", "tuni", "trisha", "urmi", "urmila", "laboni", "ratna",
    "rajia", "rokeya", "rehana", "ripa", "rimi", "rinu", "ranu", "ruba", "ruma",
    "rubina", "rubaba", "sabina", "sharifa", "shiuli", "shuva", "lamiya", "rimjhim",
    "rabeya", "roksana", "roxana", "rojina", "rozina", "reshma", "rekha",
    "popi", "papiya", "parveen", "parvin", "panna", "pallabi", "oishi", "munni",
    "morjina", "monju", "mimi", "meghla", "meghna", "lima", "liza", "lipi",
    "labonno", "konika", "kohinur", "kolpona", "jui", "jhuma", "jhumu",
    "jannati", "jannat", "irin", "ira", "iqra", "hira", "hashi", "hafsa", "habiba",
    "gulshan", "farjana", "farhin", "farin", "fahima", "elma", "eliza",
    "durba", "dola", "doli", "dimple", "champa", "chaity", "bithi", "brishti",
    "bristy", "borsha", "borna", "asma", "arpita", "arpa", "arna", "antara", "anu",
    "ankhi", "amena", "alisha", "alima", "aleya", "naznin", "nazneen", "nawrin",
    "nasima", "nargis", "nandita", "munira", "munmun", "monika", "mishti", "misha",
    "prity", "priti", "priya", "pronoti", "roksana", "reshma", "reba", "reema",
    "shahana", "shahida", "shajeda", "shahina", "sohana", "shreya",
    "tahmina", "tahera", "tahsina", "zannatul", "zobaida", "zubaida",
    "mousumi", "moumita", "monika", "moyuri", "nila", "nilufar",
    "parul", "pia", "pinki", "rozina", "selina", "setu", "shapla", "shirin",
    "tamanna", "toma", "trisha", "trishna", "maya", "mou", "meem",
})
COMMON_ROMAN_MALE_FIRST_NAMES: frozenset[str] = frozenset({
    # Original
    "hasib", "ratul", "sakib", "nayeem", "kamal", "sohel", "imran", "arif", "anik", "rahat",
    "rifat", "tamim", "mamun", "masud", "noman", "polash", "reyad", "shuvo", "tawsif",
    "jakir", "jahid", "khaled", "liton", "mehedi", "nadim", "omi", "parvez", "raisul",
    "sarower", "tanvir", "towhid", "tawheed", "tauheed", "touheed", "wasi", "yasin", "zahid", "abul", "ashik", "atik",
    "bappy", "emon", "fahim", "forhad", "habib", "hanif", "joy", "kabir", "labib", "maruf",
    # Extended BD male names
    "rakib", "rubel", "rasel", "ripon", "riaz", "raju", "ratan", "robin", "roman", "rokon",
    "sabuj", "sagar", "saif", "sajal", "sajib", "salman", "sami", "samir", "samrat", "sajid",
    "sarwar", "sazzad", "shaheen", "shahid", "shahin", "shakil", "shamsul", "sharif",
    "shariful", "shohag", "shohan", "shipon", "shawon", "shopon", "sibbir",
    "siraj", "siyam", "sohan", "sojib", "solaiman", "sujan", "sujon", "sumon", "sunny",
    "syed", "taher", "tahsin", "tamal", "tanim", "tariq", "taufik", "tuhin", "tushar",
    "wahid", "uzzal", "rajon", "rajib", "naim", "nahid", "nasim", "nabil", "mizan",
    "minhaj", "miraj", "monir", "montu", "pavel", "pappu", "palash", "pabel",
    "riyadh", "riyad", "ruhul", "razu", "razib", "razaul",
    "manik", "manir", "manu", "manzur", "milon", "mintu", "mishu", "mithu", "mobin",
    "mohsin", "mostakim", "mostafa", "motiur", "mozammel", "murshed", "murtoja",
    "lutfor", "lutfur", "likhon",
    "jaber", "jasim", "jashim", "jibon", "jishan", "jobayer", "jubair", "julfikar",
    "junaid", "juned", "junaed",
    "ibrahim", "iqbal", "ismail",
    "hridoy", "hasan", "harun", "haris", "hamim", "hamid", "halim",
    "golam", "gias", "foysal", "foisal", "fuad", "faruk", "farhan", "fardin",
    "ershad", "emrul", "emran", "ekram",
    "daud", "delowar", "delwar", "dipu",
    "chayan", "choyon", "borhan", "bulbul", "badhon", "bayazid", "belal", "bijoy", "ornob",
    "billal", "bipul", "arman", "arnab", "arnob", "arpan",
    "abir", "abid", "abu", "afzal", "ahad", "akash", "akib", "akram", "alamgir",
    "alamin", "aminul", "amjad", "anisur", "ankur", "anwar", "apurbo",
    "nayon", "nazmul", "nayem", "nayim", "nazrul", "niloy", "nipu", "nizam",
    "nobab", "nobil", "noyon",
    "omar", "omor", "osman",
    "prodip", "pradip", "pranto", "prantik",
    "rabbi", "rafique", "rafiqul", "rahim", "raihan", "rajib", "rashed", "rashedul",
    "rasul", "rayhan", "rezaul", "ridoy", "ridwan", "ripan", "roman", "rumman",
    "rumon", "russel",
    "sadik", "sadikul", "sagor", "saiful", "saifuddin", "saifur", "samiul", "samsul",
    "sanaul", "sarowar", "shafiqul", "shafiul", "shajahan", "shamim", "shamiul",
    "shifat", "showkat", "showkot", "shujon", "shuvro", "sifat", "sipu",
    "soriful", "subir", "sultan", "supto",
    "taifur", "tajul", "taohidul", "tariful", "tasriful",
    "tofael", "tomal", "tonmoy", "torab", "towfiq",
    "uzzol", "uttam",
    "zafar", "zaid", "zainal", "zaker", "zamil", "ziaul", "zobair", "zubair",
})

# First Bangla-only token (after normalize); common BD given names.
COMMON_BANGLA_FEMALE_FIRST_NAMES: frozenset[str] = frozenset({
    # Original
    "দীপা", "রিতু", "মিতু", "শিমু", "রুম্পা", "শম্পা", "তানিয়া", "লামিয়া",
    "নাবিলা", "নুসরাত", "সুমি", "সুমাইয়া", "রিমি", "প্রিয়া", "কবরী", "আয়েশা",
    "ফাতেমা", "জাহানারা", "রেখা", "শিউলি", "লিজা", "মালিহা", "ইশরাত", "সাবরিনা",
    "নাজিয়া", "ইয়াসমিন", "জেসমিন", "খাদিজা", "সালমা", "সারাহ", "নাদিয়া",
    # Extended
    "রিয়া", "তান্হা", "পূজা", "আশা", "লুনা", "মুনা", "রূপা", "হেনা", "লীনা",
    "রিনা", "মিনা", "বিনা", "টিনা", "দিনা", "নিনা", "সাদিয়া", "সাইমা", "সাইরা",
    "সানা", "সঞ্জিদা", "সান্তা", "সারা", "শান্তা", "শোভা", "শিখা", "সিমা", "সিমি",
    "সিন্থিয়া", "স্নেহা", "সোমা", "সোনালী", "সুবর্ণা", "সুফিয়া", "সুহা", "সুমনা",
    "সুরাইয়া", "স্বপ্না", "তামা", "তানিমা", "তাসফি", "তাসলিমা", "তাসমিয়া",
    "তুবা", "তুম্পা", "তুনি", "উর্মি", "উর্মিলা", "লাবণী", "লাবন্য", "রত্না",
    "রাজিয়া", "রোকেয়া", "রেহানা", "রিপা", "রানু", "রুবা", "রুমা", "রুবিনা",
    "সাবিনা", "শরিফা", "শুভা", "নাজনীন", "নাওরিন", "নাসিমা", "নার্গিস",
    "নন্দিতা", "মুনিরা", "মুনমুন", "মোনিকা", "মিষ্টি", "মিশা", "পপি", "পাপিয়া",
    "পারভীন", "পান্না", "পল্লবী", "ওইশি", "মুন্নি", "মর্জিনা", "মঞ্জু", "মিমি",
    "মেঘলা", "মেঘনা", "লিমা", "লিপি", "কণিকা", "কোহিনূর", "কল্পনা",
    "জুঁই", "ঝুমা", "ঝুমু", "জান্নাত", "জাহান", "ইরিন", "ইরা", "ইকরা",
    "হিরা", "হাশি", "হাফসা", "হাবিবা", "গুলশান", "ফারজানা", "ফারহিন", "ফাহিমা",
    "এলমা", "এলিজা", "দুর্বা", "দোলা", "চম্পা", "চৈতি", "বিথি", "বৃষ্টি", "বর্ষা",
    "আসমা", "অর্পিতা", "অর্পা", "অর্না", "অন্তরা", "অনু", "আঁখি", "আমেনা",
    "আলিশা", "আলিমা", "আলেয়া", "রাবেয়া", "রুমকি", "রিমঝিম",
    "শাহানা", "শাহিদা", "শাজেদা", "শাহিনা", "সোহানা", "সুস্মিতা", "শ্রেয়া",
    "তাহমিনা", "তাহেরা", "তাহসিনা", "জান্নাতুল", "জোবায়দা", "জুবেদা",
    "ময়না", "ময়ূরী", "মৌসুমি", "মৌমিতা", "নীলুফার", "নীলা",
    "পারুল", "পিয়া", "পিঙ্কি", "রোজিনা", "সেলিনা", "সেতু", "শাপলা", "শিরিন",
    "তামান্না", "তমা", "তৃষা", "তৃষ্ণা", "মায়া", "মৌ",
})
COMMON_BANGLA_MALE_FIRST_NAMES: frozenset[str] = frozenset({
    # Original
    "হাসিব", "রাতুল", "সাকিব", "নাঈম", "কামাল", "সোহেল", "ইমরান", "আরিফ", "অনিক", "রাহাত",
    "রিফাত", "তামিম", "মামুন", "মাসুদ", "নোমান", "শুভ", "জাহিদ", "খালেদ", "লিটন", "মেহেদি",
    "রায়হান", "তানভীর", "পারভেজ", "আশিক", "বাপ্পি", "ফাহিম", "হাবিব", "জয়",
    "কবির", "মারুফ", "রাব্বি", "রাফি", "সিয়াম", "আদনান", "রায়ান",
    # Extended
    "রাকিব", "রুবেল", "রাসেল", "রিপন", "রিয়াজ", "রাজু", "রতন", "রবিন", "রোমান", "রোকন",
    "সবুজ", "সাগর", "সাইফ", "সাজাল", "সাজিব", "সালমান", "সামি", "সামির", "সামরাট",
    "সারওয়ার", "সাজ্জাদ", "শাহীন", "শাহিদ", "শাকিল", "শামসুল", "শরিফ", "শরিফুল",
    "শোহাগ", "শোহান", "শিপন", "শাওন", "সিবির", "সিরাজ", "সোহান", "সুজন", "সুমন",
    "তাহের", "তাহসিন", "তামাল", "তানিম", "তারিক", "তোফায়েল", "তুহিন", "তুষার",
    "ওয়াহিদ", "উজ্জ্বল", "রাজন", "রাজিব", "নাহিদ", "নাসিম", "নাবিল",
    "মিজান", "মিনহাজ", "মিরাজ", "মুনির", "মন্টু", "পাভেল", "পাপ্পু", "পলাশ",
    "আকাশ", "আকিব", "আকরাম", "আলামগীর", "আলামিন", "আমিনুল", "আনোয়ার", "অপূর্ব",
    "বিজয়", "বিলাল", "বিপুল", "বাধন", "বাহার", "বুলবুল",
    "দাউদ", "দেলোয়ার", "দিপু",
    "ফয়সাল", "ফুয়াদ", "ফারুক", "ফারহান", "ফারদিন",
    "গোলাম", "গিয়াস",
    "হৃদয়", "হাসান", "হারুন", "হামিম", "হামিদ", "হালিম",
    "ইব্রাহিম", "ইকবাল", "ইসমাইল",
    "জাবের", "জাসিম", "জীবন", "জিশান", "জোবায়ের", "জুবায়ের", "জুলফিকার", "জুনায়েদ",
    "লুৎফর", "লুৎফুর", "লিখন",
    "মানিক", "মনির", "মানু", "মনজুর", "মিলন", "মিন্টু", "মিশু", "মিঠু", "মবিন",
    "মহসিন", "মুস্তাকিম", "মোস্তফা", "মতিউর", "মোজাম্মেল", "মুর্শেদ",
    "নায়েম", "নাজমুল", "নজরুল", "নিলয়", "নিপু", "নিজাম", "নওয়াব", "নবিল", "নয়ন",
    "ওমর", "ওসমান", "প্রদীপ", "প্রান্ত", "প্রান্তিক",
    "রাশেদ", "রশিদুল", "রাসুল", "রিদয়", "রিদওয়ান", "রিপান", "রুমান", "রুমন",
    "সাদিক", "সাদিকুল", "সাইফুল", "সামিউল", "শামসুল", "সানাউল", "শফিকুল", "শফিউল",
    "শাজাহান", "শামিম", "শামিউল", "শিফাত", "শওকত", "শুজন", "শুভ্র", "সিফাত",
    "সুবির", "সুলতান", "তাইফুর", "তাজুল", "তারিফুল", "তাসরিফুল", "তমাল", "তন্ময়",
    "উত্তম", "জাফর", "জায়েদ", "জয়নাল", "জাকির", "জামিল", "জিয়াউল",
    "চয়ন", "বোরহান", "আরমান", "আরনব", "আরপান",
    "আবির", "আবিদ", "আবু", "আফজাল", "আহাদ",
    "শুভ্র", "শুভ", "সৌরভ", "স্বপন", "সুপ্ত",
})


def _first_roman_name_token(t: str) -> str:
    """First all-latin token from normalized push/display name (e.g. hasina from 'hasina ahmed')."""
    if not t:
        return ""
    for part in re.split(r"[\s.\-_]+", t):
        p = part.strip().lower()
        if 2 <= len(p) <= 24 and re.fullmatch(r"[a-z]+", p):
            return p
    return ""


def _first_bangla_name_token(t: str) -> str:
    """First all-Bengali-script token (uses string already passed through _prep)."""
    if not t:
        return ""
    for part in re.split(r"[\s.\-_]+", t):
        p = part.strip()
        if 2 <= len(p) <= 14 and re.fullmatch(r"[\u0980-\u09FF]+", p):
            return p
    return ""


# Word-char class: Latin letters + Bengali letters (common range)
_RE_WORDCHAR = r"a-z0-9\u0980-\u09FF"


def _prep(text: str) -> str:
    raw = normalize_text(text or "").translate(BANGLA_DIGITS)
    return re.sub(r"\s+", " ", raw).strip().lower()


def _wrapped(text: str) -> str:
    t = _prep(text)
    if not t:
        return ""
    return f" {t} "


def _score_female_phrases(t: str) -> int:
    score = 0
    patterns = [
        (r"আমি\s+(?:একজন\s+)?(?:মেয়ে|মেয়ে|নারী|মহিলা)", 6),
        (r"আমি\s+(?:একজন\s+)?গার্ল\b", 5),
        (r"\bfemale\b", 5),
        (r"\bwoman\b", 4),
        (r"\bgirl\b", 4),
        (r"i\s*['\u2019]?\s*m\s+(?:a\s+)?(?:woman|female|girl)\b", 6),
        (r"i\s+am\s+(?:a\s+)?(?:woman|female|girl)\b", 6),
        (r"(?:female|woman)\s+(?:হই|হইসি|হইয়েছি|হয়েছি|আছি)\b", 5),
    ]
    for pattern, w in patterns:
        if re.search(pattern, t, re.IGNORECASE):
            score += w
    return score


def _score_male_phrases(t: str) -> int:
    score = 0
    patterns = [
        (r"আমি\s+(?:একজন\s+)?(?:ছেলে|পুরুষ)", 6),
        (r"\bmale\b", 5),
        (r"\bman\b", 4),
        (r"\bguy\b", 3),
        (r"\bboy\b", 3),
        (r"i\s*['\u2019]?\s*m\s+(?:a\s+)?(?:man|male|guy|boy)\b", 6),
        (r"i\s+am\s+(?:a\s+)?(?:man|male|guy|boy)\b", 6),
        (r"male\s+(?:হই|হইসি|হইয়েছি|হয়েছি|আছি)\b", 5),
    ]
    for pattern, w in patterns:
        if re.search(pattern, t, re.IGNORECASE):
            score += w
    return score


def _score_female_tokens(wrapped: str, t: str) -> int:
    score = 0
    substr_weights = [
        (" আপু ", 6),
        (" ভাবি ", 4),
        (" দিদি ", 5),
        (" আন্টি ", 4),
        (" খালা ", 3),
        (" ফুপু ", 3),
        (" মিসেস ", 3),
        (" মহিলা ", 3),
        (" নারী ", 3),
    ]
    for needle, w in substr_weights:
        if needle in wrapped:
            score += w

    # Romanized / English honorifics (word boundaries)
    latin_patterns = [
        (r"(?<![%s])apu(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 6),
        (r"(?<![%s])didi(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 5),
        (r"(?<![%s])madam(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 5),
        (r"(?<![%s])maam(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])ma'am(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 5),
        (r"(?<![%s])miss(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])mrs(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])ms(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 3),
    ]
    for pattern, w in latin_patterns:
        if re.search(pattern, t, re.IGNORECASE):
            score += w
    return score


def _penalize_third_person_brother(t: str, m_score: int) -> int:
    """Avoid treating 'আমার ভাই / amar vai' (my brother) as male self-hint."""
    if m_score <= 0:
        return m_score
    if re.search(
        r"(?:আমার|আপনার|তোমার|amar|aponar|tomar)\s+(?:ভাই|vai|bhai)\b",
        t,
        re.IGNORECASE,
    ):
        return max(0, m_score - 6)
    return m_score


def _decide_gender(f_score: int, m_score: int, min_confidence: int, margin: int) -> GenderHint:
    if f_score > 0 and m_score > 0:
        if f_score >= m_score + 3:
            return "female"
        if m_score >= f_score + 3:
            return "male"
        return ""
    if f_score >= min_confidence and f_score >= m_score + margin:
        return "female"
    if m_score >= min_confidence and m_score >= f_score + margin:
        return "male"
    return ""


def _score_push_name_male_cues(t: str) -> int:
    """Strong cues common in BD WhatsApp display names (roman + some Bangla)."""
    score = 0
    first_bn = _first_bangla_name_token(t)
    if first_bn and first_bn in COMMON_BANGLA_MALE_FIRST_NAMES:
        score += 5
    if first_bn and first_bn in COMMON_BANGLA_FEMALE_FIRST_NAMES:
        score -= 3
    first_roman = _first_roman_name_token(t)
    if first_roman and first_roman in COMMON_ROMAN_MALE_FIRST_NAMES:
        score += 5
    if first_roman and first_roman in COMMON_ROMAN_FEMALE_FIRST_NAMES:
        score -= 3
    if re.match(r"^md(?:[\s.\-_]|$)", t, re.IGNORECASE):
        score += 7
    if re.match(r"^m\.\s*d\.?", t, re.IGNORECASE):
        score += 7
    if re.search(
        r"(?:^|[\s.\-_])(?:mohammad|muhammad|muhammed|mohammed|mohd\.?)(?=[\s.\-_]|$)",
        t,
        re.IGNORECASE,
    ):
        score += 7
    if re.search(r"মোঃ|মো\.", t):
        score += 6
    if re.search(r"(?<![%s])mr\.?(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), t, re.IGNORECASE):
        score += 4
    return min(score, 10)


def _score_push_name_female_cues(t: str, wrapped: str) -> int:
    score = 0
    first_bn = _first_bangla_name_token(t)
    if first_bn and first_bn in COMMON_BANGLA_FEMALE_FIRST_NAMES:
        score += 5
    if first_bn and first_bn in COMMON_BANGLA_MALE_FIRST_NAMES:
        score -= 3
    first_roman = _first_roman_name_token(t)
    if first_roman and first_roman in COMMON_ROMAN_FEMALE_FIRST_NAMES:
        score += 5
    if first_roman and first_roman in COMMON_ROMAN_MALE_FIRST_NAMES:
        score -= 3
    if re.search(
        r"(?<![%s])(?:fatema|fatima|ayesha|aysha|aisha|sumaiya|somaiya|nusrat|tamanna|"
        r"sadia|saniya|farzana|tasnia|shahnaz|rabeya|jahanara|humaira|afrose|mehzabin|"
        r"lamiya|nabila|sabrina|ishrat|orni|maliha|samia|sultana)(?![%s])"
        % (_RE_WORDCHAR, _RE_WORDCHAR),
        t,
        re.IGNORECASE,
    ):
        score += 5
    bn_markers = [
        " খাতুন ",
        " বেগম ",
        " সুলতানা ",
        " নাহার ",
        " শিউলি ",
        " রেখা ",
        " লিজা ",
        " জাহান ",
        " আক্তার ",
    ]
    for needle in bn_markers:
        if needle in wrapped:
            score += 4
    if re.search(r"(?<![%s])begum(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), t, re.IGNORECASE):
        score += 5
    return min(score, 12)


def _score_male_tokens(wrapped: str, t: str) -> int:
    score = 0
    substr_weights = [
        (" ভাইজান ", 7),
        (" ভাইয়া ", 6),
        (" ভাইয়া ", 6),
        (" স্যার ", 5),
        (" জনাব ", 4),
        (" চাচা ", 3),
        (" মামা ", 3),
        (" খালু ", 3),
        (" ফুফু ", 2),
        (" পুরুষ ", 4),
    ]
    for needle, w in substr_weights:
        if needle in wrapped:
            score += w

    latin_patterns = [
        (r"(?<![%s])bhaiya(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 6),
        (r"(?<![%s])vaiya(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 6),
        (r"(?<![%s])bhai(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])vai(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])bro(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])sir(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 4),
        (r"(?<![%s])boss(?![%s])" % (_RE_WORDCHAR, _RE_WORDCHAR), 2),
    ]
    for pattern, w in latin_patterns:
        if re.search(pattern, t, re.IGNORECASE):
            score += w

    # Common romanized openers: "hi vai", "hello vai", "hy bro"
    opener_male = [
        r"^(?:hi|hello|hey|hy|salam|assalam)\s*,?\s*(?:vai|bhai|bro)\b",
        r"^salam\s+vai\b",
    ]
    for pattern in opener_male:
        if re.search(pattern, t, re.IGNORECASE):
            score += 3

    return score


def infer_gender_hint(text: str) -> GenderHint:
    """
    Return 'male', 'female', or '' from user-written text.
    Conservative: ambiguous or low signal -> ''.
    """
    t = _prep(text)
    if not t:
        return ""

    wrapped = _wrapped(text)
    f_score = _score_female_phrases(t) + _score_female_tokens(wrapped, t)
    m_score = _penalize_third_person_brother(
        t,
        _score_male_phrases(t) + _score_male_tokens(wrapped, t),
    )
    return _decide_gender(f_score, m_score, min_confidence=4, margin=2)


def explicit_male_self_identification(text: str) -> bool:
    """True only when the user clearly states they are male (not 'vai' used to address the shop)."""
    t = _prep(text)
    if not t:
        return False
    patterns = [
        r"আমি\s+(?:একজন\s+)?(?:ছেলে|পুরুষ)",
        r"ami\s+(?:ekjon\s+)?(?:chele|purush)\b",
        r"ami\s+(?:a\s+)?(?:boy|man|male)\b",
        r"i\s*['\u2019]?\s*m\s+(?:a\s+)?(?:man|male|guy|boy)\b",
        r"i\s+am\s+(?:a\s+)?(?:man|male|guy|boy)\b",
    ]
    return any(re.search(p, t, re.IGNORECASE) for p in patterns)


def explicit_female_self_identification(text: str) -> bool:
    """True only when the user clearly states they are female."""
    t = _prep(text)
    if not t:
        return False
    patterns = [
        r"আমি\s+(?:একজন\s+)?(?:মেয়ে|মেয়ে|নারী|মহিলা)",
        r"ami\s+(?:ekjon\s+)?meye\b",
        r"ami\s+(?:ekjon\s+)?mohila\b",
        r"ami\s+(?:a\s+)?(?:girl|woman|female)\b",
        r"i\s*['\u2019]?\s*m\s+(?:a\s+)?(?:woman|female|girl)\b",
        r"i\s+am\s+(?:a\s+)?(?:woman|female|girl)\b",
    ]
    return any(re.search(p, t, re.IGNORECASE) for p in patterns)


def message_gender_respecting_sticky(
    established: GenderHint,
    message_infer: GenderHint,
    user_text: str,
) -> GenderHint:
    """
    If we already inferred male/female (from push or prior memory), do not let the
    current message flip gender on weak cues. In BD, women often say 'vai/bhai'
    to the business; that must not be read as the customer's gender.
    Explicit self-identification always wins.
    """
    if explicit_male_self_identification(user_text):
        return "male"
    if explicit_female_self_identification(user_text):
        return "female"

    est = (established or "").strip().lower()
    cand = (message_infer or "").strip().lower()
    if cand not in ("male", "female"):
        return ""
    if est not in ("male", "female"):
        return cand
    if est == cand:
        return cand
    if est == "female" and cand == "male":
        return ""
    if est == "male" and cand == "female":
        return ""
    return cand


def first_bangla_given_token(text: str) -> str:
    """Public helper: first Bangla-script given-name token from a display string."""
    return _first_bangla_name_token(_prep(text))


def infer_gender_from_whatsapp_push_name(push_name: str) -> GenderHint:
    """
    Infer gender from WhatsApp profile / push display name only.
    Softer thresholds than chat text; uses name-specific cues plus shared honorifics.
    """
    t = _prep(push_name)
    if not t:
        return ""

    wrapped = _wrapped(push_name)
    f_score = (
        _score_push_name_female_cues(t, wrapped)
        + _score_female_phrases(t)
        + _score_female_tokens(wrapped, t)
    )
    m_score = _penalize_third_person_brother(
        t,
        _score_push_name_male_cues(t)
        + _score_male_phrases(t)
        + _score_male_tokens(wrapped, t),
    )
    return _decide_gender(f_score, m_score, min_confidence=3, margin=1)
