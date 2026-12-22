"""Arabic text cleaning, plus reading order numbers and phones with plain rules."""

import re

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})

PHONE = re.compile(r"(?<!\d)(?:\+?2)?(01(?:[ -]?\d){9})(?!\d)")
ORDER = re.compile(r"(?<!\d)(\d{5})(?!\d)(?!\s*(?:جنيه|جنية|ج\.م|egp|le\b|geneh|gneh))", re.IGNORECASE)


def normalize(text: str) -> str:
    text = text.translate(ARABIC_DIGITS).lower()
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text)  # diacritics and tatweel
    return text.translate(LETTERS)


def tokens(text: str) -> list[str]:
    """Words for keyword search, without the common Arabic prefixes."""
    words = re.findall(r"\w+", normalize(text))
    return [re.sub(r"^(?:وال|بال|فال|كال|لل|ال)(?=\w{3})", "", w) for w in words if len(w) > 1]


def find_phone(text: str) -> str | None:
    match = PHONE.search(text.translate(ARABIC_DIGITS))
    return re.sub(r"\D", "", match.group(1)) if match else None


def find_order_number(text: str) -> int | None:
    match = ORDER.search(PHONE.sub(" ", text.translate(ARABIC_DIGITS)))
    return int(match.group(1)) if match else None
