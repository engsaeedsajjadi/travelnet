import pytest

from app.locale.mobile import InvalidMobile, normalize_ir_mobile


@pytest.mark.parametrize(
    "raw",
    [
        "09121234567",
        "+989121234567",
        "989121234567",
        "00989121234567",
        "9121234567",
        "۰۹۱۲ ۱۲۳ ۴۵۶۷",
        "0912-123-4567",
    ],
)
def test_valid(raw: str) -> None:
    assert normalize_ir_mobile(raw) == "+989121234567"


@pytest.mark.parametrize(
    "raw", ["", "02112345678", "0912123456", "091212345678", "abc", "+19121234567"]
)
def test_invalid(raw: str) -> None:
    with pytest.raises(InvalidMobile):
        normalize_ir_mobile(raw)
