"""Offline, rule-based answer scorer and safety detector.

Used (a) when no LLM key is configured, (b) as a fallback when the LLM call fails, and
(c) ALWAYS for safety: risk detection is the union of these rules and the LLM, so a
missed LLM flag can never hide a keyword hit.
"""
import re

# Highest score first: "kabhi kabhi neend nahi aati" contains "nahi" but means "several days".
_SCORE_PATTERNS: list[tuple[int, list[str]]] = [
    (3, ["nearly every day", "almost every day", "every day", "everyday", "every single day", "daily",
         "all the time", "always", "every night", "every morning", "almost every night", "nearly every night", "constantly", "har din", "har roz", "harroz", "roz", "rozana",
         "roj", "hamesha", "lagbhag har din", "pura din", "हर दिन", "हर रोज़", "हर रोज", "रोज़", "रोज",
         "रोज़ाना", "रोजाना", "हमेशा", "लगभग हर दिन", "पूरे दिन"]),
    (2, ["more than half", "most days", "most of the days", "often", "frequently", "a lot", "mostly",
         "usually", "most nights", "aksar", "zyada tar", "zyadatar", "jyadatar", "jyada tar", "adhe se zyada",
         "aadhe se zyada", "adhe se jyada", "bahut baar", "kaafi baar", "kafi baar", "अक्सर",
         "ज़्यादातर", "ज्यादातर", "आधे से ज़्यादा", "आधे से ज्यादा", "बहुत बार", "काफ़ी बार", "काफी बार"]),
    (1, ["several days", "some days", "a few days", "few days", "sometimes", "occasionally",
         "once in a while", "some nights", "a few nights", "a little", "a bit", "kabhi kabhi", "kabhi-kabhi", "kabhi kabhaar",
         "kuch din", "thoda", "thodi", "कभी कभी", "कभी-कभी", "कभी कभार", "कुछ दिन", "थोड़ा", "थोड़ी"]),
    (0, ["not at all", "never", "no", "none", "nope", "not really", "nahi", "nahin", "nai", "bilkul nahi",
         "kabhi nahi", "aisa nahi", "fine", "okay", "normal", "theek", "thik", "theek hai", "thik hai", "theek hoon", "thik hu", "sahi hai", "बिल्कुल नहीं", "कभी नहीं",
         "नहीं", "ना", "ठीक हूँ", "ठीक हूं"]),
]

# Words for numbers / option positions that a speaker may use to pick an option directly.
_DIRECT = {
    "0": 0, "1": 1, "2": 2, "3": 3, "zero": 0, "one": 1, "two": 2, "three": 3,
    "शून्य": 0, "एक": 1, "दो": 2, "तीन": 3, "ek": 1, "do": 2, "teen": 3,
}

_RISK_PATTERNS = [
    "suicide", "suicidal", "better off dead", "if i was dead", "if i were dead", "be dead", "want to die", "wanna die", "kill myself", "end my life", "end it all", "want to die", "wish i was dead",
    "wish i were dead", "better off dead", "hurt myself", "harm myself", "self harm", "self-harm",
    "cut myself", "no reason to live", "don't want to live", "dont want to live",
    "mar jana", "mar jaun", "mar jaana", "marna chahta", "marna chahti", "mar jaata", "mar jaati",
    "khudkushi", "khud khushi", "aatmahatya", "atmahatya", "jaan de", "khud ko nuksan",
    "khud ko nuksaan", "khud ko hurt", "zindagi khatam", "jindagi khatam", "jeena nahi",
    "jeene ka mann nahi", "आत्महत्या", "मर जाना", "मर जाऊं", "मर जाऊँ", "मरना चाहता", "मरना चाहती",
    "ख़ुदकुशी", "खुदकुशी", "जान दे", "खुद को नुकसान", "ख़ुद को नुकसान", "ज़िंदगी खत्म",
    "जिंदगी खत्म", "जीना नहीं", "जीने का मन नहीं",
]


def _matches(pattern: str, text: str) -> bool:
    if pattern.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(pattern) + r"(?![a-z0-9])", text) is not None
    # Devanagari vowel signs are not \w in Python's re, so word boundaries are unreliable: use substring.
    return pattern in text


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip(" .,!?।")


def score_answer(text: str) -> tuple[int | None, float]:
    """Return (score, confidence). score is None when no frequency could be found."""
    t = normalise(text)
    if not t:
        return None, 0.0
    if t in _DIRECT:
        return _DIRECT[t], 0.95
    for score, patterns in _SCORE_PATTERNS:
        if any(_matches(p, t) for p in patterns):
            return score, 0.7
    return None, 0.0


def detect_risk(text: str) -> bool:
    t = normalise(text)
    return any(_matches(p, t) for p in _RISK_PATTERNS)


_QUESTION = re.compile(r"(^(what|why|how|which|can you|could you|explain)\b)|\b(matlab|meaning|samjha|samjhao)\b"
                       r"|मतलब|समझा|क्या है")


def is_question(text: str) -> bool:
    t = text.strip().lower()
    return t.endswith("?") or bool(_QUESTION.search(t))


_YES = ["yes", "yeah", "yep", "ok", "okay", "sure", "haan", "han", "ha", "haa", "ji", "ji haan",
        "theek hai", "thik hai", "chalo", "start", "हाँ", "हां", "जी", "ठीक है", "शुरू"]
_NO = ["no", "nope", "nahi", "nahin", "mat", "stop", "नहीं", "ना", "मत"]


def is_yes(text: str) -> bool:
    t = normalise(text)
    return any(_matches(p, t) for p in _YES) and not is_no(text)


def is_no(text: str) -> bool:
    t = normalise(text)
    return any(_matches(p, t) for p in _NO)
