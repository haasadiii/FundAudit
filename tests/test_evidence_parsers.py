"""Parsers for secondary price evidence (pure functions, synthetic HTML).

* Takeover Code Form 8 dealing disclosures (RNS): dates, price units
  (pence vs pounds), sides, quantities and price ranges.
* Secondary end-of-day vendor history pages and the RNS listing pages.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from fundaudit.market.alt_evidence import (
    flag_carry_forward,
    livecharts_symbol,
    parse_investegate_listing,
    parse_livecharts_history,
)
from fundaudit.market.form8 import classify_form, parse_date, parse_disclosure_html, parse_price


# --- dates -----------------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "30/06/2026",
        "30.06.2026",
        "30-06-2026",
        "2026-06-30",
        "30 June 2026",
        "30th June 2026",
        "30 th June 2026",
        "30-June-2026",
        "30-June- 2026",
        "30-Jun-26",
        "Date of dealing: 30 Jun 2026",
    ],
)
def test_parse_date_formats_seen_in_rns_filings(text):
    assert parse_date(text) == date(2026, 6, 30)


@pytest.mark.parametrize("text", ["", "N/A", "30 Foo 2026", "1,287.00"])
def test_parse_date_rejects_non_dates(text):
    assert parse_date(text) is None


# --- price units: the GBP vs GBp trap ------------------------------------------------
@pytest.mark.parametrize(
    "token, column_unit, expected, unit",
    [
        ("1,287.00p", None, "12.87", "GBP"),
        ("1287 pence", None, "12.87", "GBP"),
        ("GBX 1,287.00", None, "12.87", "GBP"),
        ("1,287.00 GBp", None, "12.87", "GBP"),
        ("12.87 GBP", None, "12.87", "GBP"),
        ("12.87 GBP/Share", None, "12.87", "GBP"),
        ("£12.87", None, "12.87", "GBP"),
        ("1,287.00", "gbx", "12.87", "GBP"),  # unit taken from the column header
        ("12.87", "gbp", "12.87", "GBP"),
        ("12.87p", "gbp", "0.1287", "GBP"),  # explicit marker beats the header
    ],
)
def test_parse_price_normalises_to_pounds(token, column_unit, expected, unit):
    value, u = parse_price(token, column_unit)
    assert value == Decimal(expected) and u == unit


def test_parse_price_without_any_unit_is_unknown():
    assert parse_price("1,287.00", None) == (Decimal("1287.00"), "UNKNOWN")
    assert parse_price("n/a", "gbp") == (None, "UNKNOWN")


@pytest.mark.parametrize(
    "title, form",
    [
        ("Form 8.3 - Beazley plc", "FORM_8_3"),
        ("Form 8.5 (EPT/RI) - Beazley plc", "FORM_8_5"),
        ("Form 8 (DD) - Beazley plc", "FORM_8_DD"),
        ("Form 8 (OPD) - Zurich", "FORM_8_OPD"),
        ("Half-year Report", None),
    ],
)
def test_classify_form(title, form):
    assert classify_form(title) == form


# --- full disclosures ------------------------------------------------------------------
FORM_83 = """
<html><head><title>Form 8.3 - Beazley plc | Investegate</title></head><body>
<h1>Form 8.3 - Beazley plc</h1>
<p>FORM 8.3</p>
<p>PUBLIC OPENING POSITION DISCLOSURE/DEALING DISCLOSURE BY A PERSON WITH INTERESTS IN RELEVANT SECURITIES REPRESENTING 1% OR MORE</p>
<table>
<tr><td>(a)</td><td>Full name of discloser:</td><td>Example Asset Management LLP</td></tr>
<tr><td>(c)</td><td>Name of offeror/offeree in relation to whose relevant securities this form relates:</td><td>Beazley plc</td></tr>
<tr><td>(e)</td><td>Date position held/dealing undertaken:</td>
    <td>For an opening position disclosure, state the latest practicable date prior to the disclosure</td><td>30 th June 2026</td></tr>
</table>
<p>3. DEALINGS (Note 5)</p>
<p>(a) Purchases and sales</p>
<table>
<tr><th>Class of relevant security</th><th>Purchase/sale</th><th>Number of securities</th><th>Price per unit (GBp)</th></tr>
<tr><td>5p ordinary</td><td>Purchase</td><td>1,000</td><td>1,287.00</td></tr>
<tr><td>5p ordinary</td><td>Sale</td><td>500</td><td>12.86 GBP</td></tr>
<tr><td>5p ordinary</td><td>Purchase</td><td>2,500</td><td>1,285.50p</td></tr>
</table>
<p>(b) Cash-settled derivative transactions</p>
<table><tr><td>CFD</td><td>Long</td><td>9,999</td><td>1,300.00</td></tr></table>
<table><tr><td>Date of disclosure:</td><td>01 July 2026</td></tr></table>
</body></html>
"""

FORM_85 = """
<p>FORM 8.5 (EPT/RI)</p>
<table><tr><td>(a) Name of exempt principal trader:</td></tr><tr><td>Broker Securities Ltd</td></tr>
<tr><td>(d) Date dealing undertaken:</td><td>30/06/2026</td></tr></table>
<p>(a) Purchases and sales</p>
<table>
<tr><th>Class of relevant security</th><th>Purchases/sales</th><th>Total number of securities</th>
    <th>Highest price per unit paid/received (£)</th><th>Lowest price per unit paid/received (£)</th></tr>
<tr><td>5p ordinary</td><td>Purchases</td><td>10,000</td><td>12.8725</td><td>12.8536</td></tr>
</table>
<p>(b) Cash-settled derivative transactions</p>
"""


def test_form_83_header_discloser_date_and_units():
    d = parse_disclosure_html(FORM_83)
    assert d.form_type == "FORM 8.3"  # the form header, not the page title
    assert d.discloser == "Example Asset Management LLP"
    assert d.offeree == "Beazley plc"
    assert d.dealing_date == date(2026, 6, 30)  # instruction text is skipped
    assert d.disclosure_date == date(2026, 7, 1)
    got = [(x.side, x.quantity, x.price_low, x.price_high, x.price_unit) for x in d.dealings]
    assert got == [
        (
            "PURCHASE",
            Decimal("1000"),
            Decimal("12.87"),
            Decimal("12.87"),
            "GBP",
        ),  # pence from column header
        ("SALE", Decimal("500"), Decimal("12.86"), Decimal("12.86"), "GBP"),  # explicit GBP
        ("PURCHASE", Decimal("2500"), Decimal("12.855"), Decimal("12.855"), "GBP"),  # explicit p
    ]  # the derivative line in (b) is not a share dealing


def test_form_85_price_range_in_pounds():
    d = parse_disclosure_html(FORM_85)
    assert d.discloser == "Broker Securities Ltd"
    assert d.dealing_date == date(2026, 6, 30)
    (x,) = d.dealings
    assert (x.side, x.quantity, x.price_high, x.price_low, x.price_unit) == (
        "PURCHASE",
        Decimal("10000"),
        Decimal("12.8725"),
        Decimal("12.8536"),
        "GBP",
    )


def test_ambiguous_unit_is_flagged_not_guessed():
    html = FORM_85.replace(" (£)", "")
    (x,) = parse_disclosure_html(html).dealings
    assert x.price_unit == "UNKNOWN"


def test_derivatives_only_disclosure_has_no_share_dealings():
    html = "<p>FORM 8.3</p><table><tr><td>Date of dealing:</td><td>30/06/2026</td></tr></table><p>(b) Cash-settled derivative transactions</p>"
    d = parse_disclosure_html(html)
    assert d.dealings == [] and "no purchases-and-sales section" in d.parse_notes


# --- secondary vendor & listing pages ------------------------------------------------------
VENDOR_PAGE = """
<table><tr><th>Date</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th></tr>
<tr><td class="d">01/07/2026</td><td>1,287.00</td><td>1,288.00</td><td>1,286.00</td><td>1,287.50</td><td>900,000</td></tr>
<tr><td class="d">30/06/2026</td><td>1,285.50</td><td>1,287.00</td><td>1,285.50</td><td>1,287.00</td><td>1,070,010</td></tr>
<tr><td class="d">29/06/2026</td><td>1,285.50</td><td>1,287.00</td><td>1,285.50</td><td>1,287.00</td><td>1,070,010</td></tr>
</table>
"""


def test_parse_vendor_history_and_carry_forward():
    rows = flag_carry_forward(parse_livecharts_history(VENDOR_PAGE))
    assert [r["price_date"] for r in rows] == [
        date(2026, 6, 29),
        date(2026, 6, 30),
        date(2026, 7, 1),
    ]
    r30 = rows[1]
    assert (r30["open"], r30["high"], r30["low"], r30["close"], r30["volume"]) == (
        1285.5,
        1287.0,
        1285.5,
        1287.0,
        1070010.0,
    )
    # 30-Jun repeats 29-Jun's OHLCV exactly -> not an observation of trading on 30-Jun
    assert [r["carry_forward_flag"] for r in rows] == [False, True, False]


@pytest.mark.parametrize(
    "ticker, symbol", [("BEZ.L", "BEZ"), ("NG.L", "NG."), ("RR.L", "RR."), ("AZN.L", "AZN")]
)
def test_vendor_symbol_for_short_tidms(ticker, symbol):
    assert livecharts_symbol(ticker) == symbol


def test_parse_rns_listing():
    page = """
    <tr><td>01 Jul 2026</td><td>07:00</td><td><a href="https://www.investegate.co.uk/announcement/rns/beazley--bez/form-8-3-beazley-plc/9645001"
        class="x">Form 8.3 - <b>Beazley plc</b></a></td></tr>
    <tr><td>01 Jul 2026</td><td><a href="https://www.investegate.co.uk/announcement/prn/beazley--bez/form-8-5-beazley-plc/9645002">Form 8.5 (EPT/RI) - Beazley plc</a></td></tr>
    <tr><td>02 Jul 2026</td><td><a href="https://www.investegate.co.uk/company/BEZ">company page</a></td></tr>
    """
    rows = parse_investegate_listing(page)
    assert [(r["published_date"], r["announcement_id"], r["title"]) for r in rows] == [
        (date(2026, 7, 1), "9645001", "Form 8.3 - Beazley plc"),
        (date(2026, 7, 1), "9645002", "Form 8.5 (EPT/RI) - Beazley plc"),
    ]
