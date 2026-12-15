from decimal import Decimal

import pytest

from fundaudit.reference.isin import is_valid_isin, isin_check_digit
from fundaudit.utils.numbers import parse_amount


@pytest.mark.parametrize(
    "text, expected",
    [
        ("322,492,819.90", Decimal("322492819.90")),
        ("-7,834,432.66", Decimal("-7834432.66")),
        ("(1,234.56)", Decimal("-1234.56")),
        ("0.65", Decimal("0.65")),
        ("1,200,744.7439", Decimal("1200744.7439")),
        ("37,340", Decimal("37340")),
        ("−5.00", Decimal("-5.00")),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("bad", ["", "abc", "1.2.3", "12,34a", "EUR 5"])
def test_parse_amount_rejects_non_amounts(bad):
    with pytest.raises(ValueError):
        parse_amount(bad)


def test_parse_amount_is_exact():
    # float arithmetic would not give exactly 0.3; Decimal must
    assert parse_amount("0.10") + parse_amount("0.20") == Decimal("0.30")


@pytest.mark.parametrize(
    "isin",
    [
        "US0378331005",
        "DE0007164600",
        "GB00BP6MXD84",
        "CH1499059983",
        "AT0000BAWAG2",
        "NL0015001FS8",
        "DE000ENER6Y0",
    ],
)
def test_valid_isins(isin):
    assert is_valid_isin(isin)


@pytest.mark.parametrize(
    "isin", ["US0378331006", "DE000716460", "XX", None, "de0007164600", "GB00BP6MXD8A"]
)
def test_invalid_isins(isin):
    assert not is_valid_isin(isin)


def test_check_digit_known_value():
    assert isin_check_digit("US037833100") == 5
