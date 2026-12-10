"""Persian text normalisation for search (Arabic Yeh/Kaf, diacritics, ZWNJ, digits)."""

from __future__ import annotations

import re

_MAP = str.maketrans(
    {
        "ي": "ی",
        "ى": "ی",
        "ك": "ک",
        "ة": "ه",
        "ۀ": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "\u200c": " ",
        "\u200f": "",
        "\u200e": "",
    }
)
_DIACRITICS = re.compile(r"[ً-ٰٟـ]")


def normalize_fa(text: str) -> str:
    t = _DIACRITICS.sub("", text.translate(_MAP)).lower()
    return re.sub(r"\s+", " ", t).strip()
