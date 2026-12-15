"""ISIN structural validation (ISO 6166).

A valid check digit proves the identifier is well-formed — it does not prove
it belongs to the security. Ownership of the identifier is evidenced by the
other mapping tests (quote currency, issuer name, price agreement, domicile).
"""

from __future__ import annotations

import re

ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")


def isin_check_digit(body: str) -> int:
    """Compute the ISIN check digit for the first 11 characters."""
    digits = "".join(str(int(ch, 36)) for ch in body.upper())
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:  # double every second digit from the right
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


def is_valid_isin(isin: str | None) -> bool:
    if not isin or not ISIN_RE.match(isin):
        return False
    return isin_check_digit(isin[:11]) == int(isin[11])
