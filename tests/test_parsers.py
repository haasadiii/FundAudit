"""Line-grammar unit tests for the statement parsers (no PDF needed)."""

from decimal import Decimal

from fundaudit.extract.pdf_reader import PageText, normalise_text
from fundaudit.extract.statements import (
    HOLDING_RE,
    SUBTOTAL_RE,
    parse_fx_note,
    parse_investments,
)


def _page(lines, printed=23):
    header = (
        "Annual report 23",
        "LUXFUNDS - EQUITY EUROPE",
        "Statement of investments and other net assets",
    )
    return PageText(pdf_index=printed, printed_page=printed, lines=header + tuple(lines))


def test_holding_line_with_digits_in_name():
    m = HOLDING_RE.match("GBP 72,980 3i Group Plc 3,366,648.01 2,106,320.27 0.63")
    assert m and m["description"] == "3i Group Plc" and m["quantity"] == "72,980"


def test_holding_line_with_apostrophe_and_ampersand():
    assert (
        HOLDING_RE.match("GBP 177,643 St James's Place Plc 2,463,190.80 2,498,566.67 0.75")[
            "description"
        ]
        == "St James's Place Plc"
    )
    assert (
        HOLDING_RE.match("EUR 25,782 Henkel AG & Co KGaA Pref 1,848,860.22 1,896,008.28 0.57")[
            "description"
        ]
        == "Henkel AG & Co KGaA Pref"
    )


def test_subtotal_line():
    m = SUBTOTAL_RE.match("24,526,638.47 28,327,581.11 8.47")
    assert m and m["market_value"] == "28,327,581.11"


def test_normalise_text_curly_quotes():
    assert normalise_text("L’Oréal SA") == "L'Oréal SA"


def test_parse_investments_assigns_subtotals_and_flags_unparsed():
    lines = [
        "as at 30th June 2026",
        "(in EUR)",
        "Investments in securities",
        "Shares",
        "CHF 10 Alpha AG 100.00 110.00 1.10",
        "CHF 20 Beta AG 200.00 220.00 2.20",
        "300.00 330.00 3.30",
        "DKK 5 Gamma AS B 50.00 55.00 0.55",
        "THIS LINE IS GARBAGE 12",
        "Total investments in securities 350.00 385.00 3.85",
        "Cash at banks 10.00 0.10",
        "Other net assets/(liabilities) -5.00 -0.05",
        "Total 390.00 100.00",
    ]
    holdings, subtotals, totals, unparsed = parse_investments([_page(lines)])
    assert list(holdings["holding_id"]) == ["H001", "H002", "H003"]
    assert holdings["market_value_eur"].sum() == Decimal("385.00")
    assert subtotals.iloc[0]["currency"] == "CHF" and subtotals.iloc[0]["holdings_in_block"] == 2
    assert set(totals["line_item"]) == {
        "Total investments in securities",
        "Cash at banks",
        "Other net assets/(liabilities)",
        "Total",
    }
    assert len(unparsed) == 1 and unparsed[0]["raw_line"] == "THIS LINE IS GARBAGE 12"
    assert (holdings["asset_type"] == "Shares").all()


def test_parse_fx_note_reads_only_note_k():
    page = PageText(
        pdf_index=130,
        printed_page=130,
        lines=(
            "Annual report 130",
            "Notes to the financial statements (continued)",
            "as at 30th June 2026",
            "1 EUR = 1.1431000 USD US Dollar",  # note 2 i) - must be ignored
            "k) Conversion of foreign currencies",
            "At the date of the financial statements, the exchange rates used are the following :",
            "1 EUR = 0.9220816 CHF Swiss Franc",
            "0.8613518 GBP Pound Sterling",
            "1 USD = 0.8748141 EUR Euro",
            "l) Other receivables / Other liabilities",
        ),
    )
    fx = parse_fx_note([page])
    assert list(zip(fx["base_currency"], fx["quote_currency"])) == [
        ("EUR", "CHF"),
        ("EUR", "GBP"),
        ("USD", "EUR"),
    ]
    assert fx.loc[fx["quote_currency"] == "GBP", "rate"].iloc[0] == Decimal("0.8613518")
