"""Gregorian -> Jalali (Solar Hijri) conversion, enough for month boundaries.

Algorithm from jalaali-js (MIT), valid for Jalali years -61..3177.
"""

from __future__ import annotations

from datetime import date, timedelta

_BREAKS = [
    -61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262,
    2324, 2394, 2456, 3178,
]  # fmt: skip


def _jal_cal(jy: int) -> tuple[int, int]:
    """(gregorian year of Farvardin 1, March day of Farvardin 1)."""
    gy = jy + 621
    leap_j = -14
    jp = _BREAKS[0]
    jump = 0
    for jm in _BREAKS[1:]:
        jump = jm - jp
        if jy < jm:
            break
        leap_j += jump // 33 * 8 + (jump % 33) // 4
        jp = jm
    n = jy - jp
    leap_j += n // 33 * 8 + ((n % 33) + 3) // 4
    if jump % 33 == 4 and jump - n == 4:
        leap_j += 1
    leap_g = gy // 4 - (gy // 100 + 1) * 3 // 4 - 150
    march = 20 + leap_j - leap_g
    return gy, march


def to_jalali(d: date) -> tuple[int, int, int]:
    jy = d.year - 621
    gy, march = _jal_cal(jy)
    farvardin1 = date(gy, 3, march)
    if d < farvardin1:
        jy -= 1
        gy, march = _jal_cal(jy)
        farvardin1 = date(gy, 3, march)
    k = (d - farvardin1).days
    if k < 186:
        return jy, k // 31 + 1, k % 31 + 1
    k -= 186
    return jy, k // 30 + 7, k % 30 + 1


def jalali_month_start(d: date) -> date:
    """Gregorian date of the first day of d's Jalali month."""
    return d - timedelta(days=to_jalali(d)[2] - 1)
