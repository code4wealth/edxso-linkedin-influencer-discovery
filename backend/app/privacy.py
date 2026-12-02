import re
import unicodedata

_EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@(?:[\w-]+\.)+[\w-]+")
_PHONE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?"
    r"(?:\d{5}[\s.-]\d{5}|(?:\(\d{2,4}\)[\s.-]?|\d{2,4}[\s.-]?)?"
    r"\d{3,4}[\s.-]?\d{4})(?!\w)"
)


def redact_contact_details(text: str) -> tuple[str, int, int]:
    text, emails = _EMAIL.subn(" ", text)
    text, phones = _PHONE.subn(" ", text)
    return text, emails, phones


def contains_contacts(text: str, *, identifier: bool = False) -> bool:
    # Numeric media/profile IDs are not contact phone numbers.
    return bool(_EMAIL.search(text) or (not identifier and _PHONE.search(text)))


def sanitize_text(text: str, *, compact: bool = True) -> tuple[str, int]:
    visible = "".join(
        char for char in text if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf"}
    )
    cleaned, emails, phones = redact_contact_details(visible)
    count = emails + phones
    if compact:
        cleaned = " ".join(cleaned.split())
    elif count:
        cleaned = cleaned.strip()
    return cleaned, count
