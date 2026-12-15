"""Exact parsing of amounts as printed in financial statements.

Amounts are parsed into :class:`decimal.Decimal` so that footing and
reconciliation are exact to the cent — floating point is only used for
ratios (e.g. price differences in basis points), never for control totals.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_AMOUNT_RE = re.compile(r"^\(?-?[\d,]*\d(?:\.\d+)?\)?$")


def parse_amount(text: str) -> Decimal:
    """Parse '1,234.56', '-7,834,432.66' or '(1,234.56)' into a Decimal.

    Raises ValueError for anything that is not a well-formed printed amount,
    so that a mis-aligned column can never be silently read as a number.
    """
    raw = text.strip().replace("−", "-")  # unicode minus
    if not raw or not _AMOUNT_RE.match(raw):
        raise ValueError(f"not a printed amount: {text!r}")
    negative = raw.startswith("-") or (raw.startswith("(") and raw.endswith(")"))
    digits = raw.strip("()").lstrip("-").replace(",", "")
    try:
        value = Decimal(digits)
    except InvalidOperation as exc:  # pragma: no cover - guarded by regex
        raise ValueError(f"not a printed amount: {text!r}") from exc
    return -value if negative else value


def to_float(value: Decimal | None) -> float | None:
    return None if value is None else float(value)
