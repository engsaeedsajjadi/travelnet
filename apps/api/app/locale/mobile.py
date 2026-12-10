"""Iranian mobile number normalisation (E.164, +989XXXXXXXXX)."""

from __future__ import annotations

import re

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_MOBILE_RE = re.compile(r"^(?:\+98|0098|98|0)?(9\d{9})$")


class InvalidMobile(ValueError):
    pass


def normalize_ir_mobile(raw: str) -> str:
    """Accepts 09121234567, +989121234567, 989121234567, Persian/Arabic digits, spaces, dashes."""
    cleaned = re.sub(r"[\s\-()]", "", raw.translate(_DIGIT_MAP))
    m = _MOBILE_RE.match(cleaned)
    if not m:
        raise InvalidMobile("Invalid Iranian mobile number")
    return f"+98{m.group(1)}"
