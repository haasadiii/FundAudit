"""Structured extraction of the sub-fund financial statements.

Each parser walks the text lines of the relevant pages with explicit, anchored
regular expressions. Every extracted record carries lineage columns
(``page``, ``line_no``, ``raw_line``). Lines inside a parsed region that match
no rule are returned as *unparsed* so that completeness of the extraction is
itself testable — a silently skipped holding is the worst possible failure.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

from fundaudit.extract.pdf_reader import (
    PageText,
    find_section_pages,
    pages_by_printed_number,
    read_pages,
)
from fundaudit.utils.numbers import parse_amount

log = logging.getLogger(__name__)

AMT = r"-?[\d,]+\.\d{2}"
QTY = r"[\d,]+(?:\.\d+)?"
PCT = r"-?\d+\.\d{2}"

# --- line grammars ---------------------------------------------------------
HOLDING_RE = re.compile(
    rf"^(?P<currency>[A-Z]{{3}}) (?P<quantity>{QTY}) (?P<description>.+?) "
    rf"(?P<cost>{AMT}) (?P<market_value>{AMT}) (?P<pct>{PCT})$"
)
SUBTOTAL_RE = re.compile(rf"^(?P<cost>{AMT}) (?P<market_value>{AMT}) (?P<pct>{PCT})$")
TOTAL_INVEST_RE = re.compile(
    rf"^Total investments in securities (?P<cost>{AMT}) (?P<market_value>{AMT}) (?P<pct>{PCT})$"
)
CASH_RE = re.compile(rf"^Cash at banks (?P<amount>{AMT}) (?P<pct>{PCT})$")
OTHER_RE = re.compile(rf"^Other net assets/\(liabilities\) (?P<amount>{AMT}) (?P<pct>{PCT})$")
GRAND_TOTAL_RE = re.compile(rf"^Total (?P<amount>{AMT}) (?P<pct>{PCT})$")
LABEL_AMOUNT_RE = re.compile(rf"^(?P<label>[A-Za-z\-(\"].*?) (?P<amount>{AMT})$")
SHARE_CLASS_RE = re.compile(
    rf"^(?P<share_class>[A-Za-z][\w-]*) (?P<shares>[\d,]+\.\d{{4}}) (?P<currency>[A-Z]{{3}}) "
    rf"(?P<nav_per_share>{AMT}) (?P<net_assets>{AMT})$"
)
NAV_HISTORY_RE = re.compile(
    rf"^(?P<share_class>[A-Za-z][\w-]*) (?P<currency>[A-Z]{{3}}) (?P<prior>{AMT}) (?P<current>{AMT})$"
)
TNA_HISTORY_RE = re.compile(rf"^(?P<currency>[A-Z]{{3}}) (?P<prior>{AMT}) (?P<current>{AMT})$")
SHARES_MOVE_RE = re.compile(
    r"^(?P<share_class>[A-Za-z][\w-]*) (?P<opening>[\d,]+\.\d{4}) (?P<issued>[\d,]+\.\d{4}) "
    r"(?P<redeemed>-?[\d,]+\.\d{4}) (?P<closing>[\d,]+\.\d{4})$"
)
DATES_HEADER_RE = re.compile(r"(\d{2}\.\d{2}\.\d{4}) (\d{2}\.\d{2}\.\d{4})$")
CLASSIFICATION_RE = re.compile(r"^(?P<bucket>.+?) (?P<pct>\d+\.\d{2}) %$")
FX_LINE_RE = re.compile(
    r"^(?:1 (?P<base>[A-Z]{3}) = )?(?P<rate>\d+\.\d+) (?P<currency>[A-Z]{3}) (?P<name>[A-Za-z ]+)$"
)

# Page furniture that legitimately carries no data.
INVESTMENT_NOISE = [
    re.compile(p)
    for p in (
        r"^Annual report \d+$",
        r"^Statement of investments and other net assets",
        r"^as at ",
        r"^\(in [A-Z]{3}\)$",
        r"^Currency Number / Description Cost Market value % of$",
        r"^nominal total net$",
        r"^value assets \*$",
        r"^\* Minor differences may arise",
        r"^The accompanying notes are an integral part",
    )
]
ASSET_TYPE_HEADERS = {
    "Shares": "Shares",
    "Bonds": "Bonds",
    "Open-ended investment funds": "Investment funds",
    "Closed-ended investment funds": "Investment funds",
    "Warrants and rights": "Warrants and rights",
}
SECTION_HEADERS = (
    "Investments in securities",
    "Transferable securities admitted to an official stock",
    "exchange listing",
    "Transferable securities dealt in on another regulated market",
    "Other transferable securities",
)


@dataclass
class ExtractionResult:
    source_pdf: Path
    sub_fund: str
    page_map: pd.DataFrame
    net_assets: pd.DataFrame
    share_classes: pd.DataFrame
    operations: pd.DataFrame
    tna_history: pd.DataFrame
    nav_history: pd.DataFrame
    share_movements: pd.DataFrame
    holdings: pd.DataFrame
    currency_subtotals: pd.DataFrame
    portfolio_totals: pd.DataFrame
    classification: pd.DataFrame
    fx_rates: pd.DataFrame
    policies: pd.DataFrame
    unparsed: pd.DataFrame
    warnings: list[str] = field(default_factory=list)

    def tables(self) -> dict[str, pd.DataFrame]:
        return {
            "pdf_page_map": self.page_map,
            "pdf_net_assets": self.net_assets,
            "pdf_share_classes": self.share_classes,
            "pdf_operations": self.operations,
            "pdf_tna_history": self.tna_history,
            "pdf_nav_history": self.nav_history,
            "pdf_share_movements": self.share_movements,
            "pdf_holdings": self.holdings,
            "pdf_currency_subtotals": self.currency_subtotals,
            "pdf_portfolio_totals": self.portfolio_totals,
            "pdf_classification": self.classification,
            "pdf_fx_rates": self.fx_rates,
            "pdf_policies": self.policies,
            "pdf_unparsed_lines": self.unparsed,
        }


def _iter_lines(pages: list[PageText], skip_header: int = 0):
    for page in pages:
        for idx, line in enumerate(page.lines):
            if idx < skip_header:
                continue
            yield page, idx + 1, line


def _dec(match: re.Match, name: str) -> Decimal:
    return parse_amount(match.group(name))


def _lineage(page: PageText, line_no: int, line: str) -> dict:
    return {
        "page": page.printed_page,
        "pdf_index": page.pdf_index,
        "line_no": line_no,
        "raw_line": line,
    }


# --- statement of net assets ------------------------------------------------
def parse_net_assets(pages: list[PageText]) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    rows, classes, unparsed = [], [], []
    section = None
    in_classes = False
    order = 0
    for page, line_no, line in _iter_lines(pages, skip_header=5):
        if line in ("Assets", "Liabilities"):
            section = line
            continue
        if line.startswith("Breakdown of net assets per share class"):
            in_classes = True
            continue
        if line.startswith("The accompanying notes"):
            continue
        if in_classes:
            m = SHARE_CLASS_RE.match(line)
            if m:
                classes.append(
                    {
                        "share_class": m.group("share_class"),
                        "shares_outstanding": _dec(m, "shares"),
                        "currency": m.group("currency"),
                        "nav_per_share": _dec(m, "nav_per_share"),
                        "net_assets_eur": _dec(m, "net_assets"),
                        **_lineage(page, line_no, line),
                    }
                )
                continue
            if re.fullmatch(AMT, line):
                rows.append(
                    {
                        "order_no": (order := order + 1),
                        "section": "Share classes",
                        "line_item": "Total net assets per share class breakdown",
                        "role": "class_total",
                        "amount_eur": parse_amount(line),
                        **_lineage(page, line_no, line),
                    }
                )
                continue
            # column-header text of the share class table carries no digits
            if not re.search(r"\d", line):
                continue
            unparsed.append({"region": "net_assets", **_lineage(page, line_no, line)})
            continue
        m = LABEL_AMOUNT_RE.match(line)
        if m:
            label = m.group("label").strip()
            if label.startswith("Total assets"):
                role = "total_assets"
            elif label.startswith("Total liabilities"):
                role = "total_liabilities"
            elif label.startswith("Net assets at the end"):
                role = "net_assets"
            elif section == "Assets":
                role = "asset_item"
            elif section == "Liabilities":
                role = "liability_item"
            else:
                role = "other"
            rows.append(
                {
                    "order_no": (order := order + 1),
                    "section": section or "",
                    "line_item": label,
                    "role": role,
                    "amount_eur": _dec(m, "amount"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        unparsed.append({"region": "net_assets", **_lineage(page, line_no, line)})
    return pd.DataFrame(rows), pd.DataFrame(classes), unparsed


# --- statement of operations ------------------------------------------------
def parse_operations(pages: list[PageText]) -> tuple[pd.DataFrame, list[dict]]:
    rows, unparsed = [], []
    section = ""
    context = ""
    order = 0
    for page, line_no, line in _iter_lines(pages, skip_header=5):
        if line in ("Income", "Expenses"):
            section, context = line, ""
            continue
        if line.startswith("Net realised gain/(loss)") and not LABEL_AMOUNT_RE.match(line):
            section, context = "Realised", "Net realised gain/(loss)"
            continue
        if line.startswith(
            "Net variation of the unrealised gain/(loss)"
        ) and not LABEL_AMOUNT_RE.match(line):
            section, context = "Unrealised", "Net variation of the unrealised gain/(loss)"
            continue
        if line.startswith("The accompanying notes"):
            continue
        m = LABEL_AMOUNT_RE.match(line)
        if not m:
            unparsed.append({"region": "operations", **_lineage(page, line_no, line)})
            continue
        label = m.group("label").strip()
        full_label = f"{context} {label}" if label.startswith("- ") and context else label
        if label == "Total income":
            role, section_now = "total_income", "Income"
        elif label == "Total expenses":
            role, section_now = "total_expenses", "Expenses"
        elif section == "Income" and not label.startswith("Total"):
            role, section_now = "income_item", "Income"
        elif section == "Expenses" and not label.startswith("Total"):
            role, section_now = "expense_item", "Expenses"
        elif label.startswith("- ") and section == "Realised":
            role, section_now = "realised_item", "Realised"
        elif label.startswith("- ") and section == "Unrealised":
            role, section_now = "unrealised_item", "Unrealised"
        else:
            role, section_now = "result_line", "Results and capital"
        if label in ("Total income", "Total expenses"):
            section = ""
        rows.append(
            {
                "order_no": (order := order + 1),
                "section": section_now,
                "line_item": full_label,
                "role": role,
                "amount_eur": _dec(m, "amount"),
                **_lineage(page, line_no, line),
            }
        )
    return pd.DataFrame(rows), unparsed


# --- statistical information -----------------------------------------------
def parse_statistics(
    pages: list[PageText],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict]]:
    tna, nav, moves, unparsed = [], [], [], []
    block = None
    prior_date = current_date = None
    for page, line_no, line in _iter_lines(pages, skip_header=5):
        dates = DATES_HEADER_RE.search(line)
        if line.startswith("Total net assets Currency"):
            block = "tna"
        elif line.startswith("Net asset value per Currency"):
            block = "nav"
        elif line.startswith("Number of shares outstanding"):
            block = "shares"
            continue
        if dates:
            prior_date = datetime.strptime(dates.group(1), "%d.%m.%Y").date()
            current_date = datetime.strptime(dates.group(2), "%d.%m.%Y").date()
            continue
        if line in ("share class", "beginning of the year end of the year"):
            continue
        if block == "tna" and (m := TNA_HISTORY_RE.match(line)):
            for d, key in ((prior_date, "prior"), (current_date, "current")):
                tna.append(
                    {
                        "as_of": d,
                        "currency": m.group("currency"),
                        "total_net_assets": _dec(m, key),
                        **_lineage(page, line_no, line),
                    }
                )
            continue
        if block == "nav" and (m := NAV_HISTORY_RE.match(line)):
            for d, key in ((prior_date, "prior"), (current_date, "current")):
                nav.append(
                    {
                        "as_of": d,
                        "share_class": m.group("share_class"),
                        "currency": m.group("currency"),
                        "nav_per_share": _dec(m, key),
                        **_lineage(page, line_no, line),
                    }
                )
            continue
        if block == "shares" and (m := SHARES_MOVE_RE.match(line)):
            moves.append(
                {
                    "share_class": m.group("share_class"),
                    "opening_shares": parse_amount(m.group("opening")),
                    "issued_shares": parse_amount(m.group("issued")),
                    "redeemed_shares": parse_amount(m.group("redeemed")),
                    "closing_shares": parse_amount(m.group("closing")),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        unparsed.append({"region": "statistics", **_lineage(page, line_no, line)})
    return pd.DataFrame(tna), pd.DataFrame(nav), pd.DataFrame(moves), unparsed


# --- statement of investments -----------------------------------------------
def parse_investments(
    pages: list[PageText],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict]]:
    holdings, subtotals, totals, unparsed = [], [], [], []
    asset_type = None
    current_ccy = None
    block_count = 0
    for page, line_no, line in _iter_lines(pages, skip_header=3):
        if any(rx.match(line) for rx in INVESTMENT_NOISE):
            continue
        if line in ASSET_TYPE_HEADERS:
            asset_type = ASSET_TYPE_HEADERS[line]
            continue
        if line.startswith(SECTION_HEADERS):
            continue
        if m := TOTAL_INVEST_RE.match(line):
            totals.append(
                {
                    "line_item": "Total investments in securities",
                    "cost_eur": _dec(m, "cost"),
                    "market_value_eur": _dec(m, "market_value"),
                    "pct_net_assets": _dec(m, "pct"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        if m := CASH_RE.match(line):
            totals.append(
                {
                    "line_item": "Cash at banks",
                    "cost_eur": None,
                    "market_value_eur": _dec(m, "amount"),
                    "pct_net_assets": _dec(m, "pct"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        if m := OTHER_RE.match(line):
            totals.append(
                {
                    "line_item": "Other net assets/(liabilities)",
                    "cost_eur": None,
                    "market_value_eur": _dec(m, "amount"),
                    "pct_net_assets": _dec(m, "pct"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        if m := GRAND_TOTAL_RE.match(line):
            totals.append(
                {
                    "line_item": "Total",
                    "cost_eur": None,
                    "market_value_eur": _dec(m, "amount"),
                    "pct_net_assets": _dec(m, "pct"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        if m := HOLDING_RE.match(line):
            ccy = m.group("currency")
            if ccy != current_ccy:
                current_ccy, block_count = ccy, 0
            block_count += 1
            holdings.append(
                {
                    "holding_no": len(holdings) + 1,
                    "asset_type": asset_type,
                    "currency": ccy,
                    "quantity": parse_amount(m.group("quantity")),
                    "description": m.group("description").strip(),
                    "cost_eur": _dec(m, "cost"),
                    "market_value_eur": _dec(m, "market_value"),
                    "pct_net_assets": _dec(m, "pct"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        if (m := SUBTOTAL_RE.match(line)) and current_ccy:
            subtotals.append(
                {
                    "currency": current_ccy,
                    "holdings_in_block": block_count,
                    "cost_eur": _dec(m, "cost"),
                    "market_value_eur": _dec(m, "market_value"),
                    "pct_net_assets": _dec(m, "pct"),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        unparsed.append({"region": "investments", **_lineage(page, line_no, line)})

    df = pd.DataFrame(holdings)
    if not df.empty:
        df.insert(0, "holding_id", [f"H{n:03d}" for n in df["holding_no"]])
    return df, pd.DataFrame(subtotals), pd.DataFrame(totals), unparsed


# --- classification ---------------------------------------------------------
def parse_classification(pages: list[PageText]) -> tuple[pd.DataFrame, list[dict]]:
    rows, unparsed = [], []
    kind = None
    for page, line_no, line in _iter_lines(pages, skip_header=4):
        if line == "Industrial classification":
            kind = "industrial"
            continue
        if line == "Geographical classification":
            kind = "geographical"
            continue
        if line.startswith("(") or line.startswith("The accompanying"):
            continue
        if (m := CLASSIFICATION_RE.match(line)) and kind:
            rows.append(
                {
                    "classification": kind,
                    "bucket": m.group("bucket"),
                    "pct_net_assets": parse_amount(m.group("pct")),
                    **_lineage(page, line_no, line),
                }
            )
            continue
        unparsed.append({"region": "classification", **_lineage(page, line_no, line)})
    return pd.DataFrame(rows), unparsed


# --- notes: FX rates and accounting policies --------------------------------
def parse_fx_note(pages: list[PageText]) -> pd.DataFrame:
    """Parse the closing exchange rates disclosed in note 2 k)."""
    rows = []
    in_k = False
    base = None
    started = False
    for page, line_no, line in _iter_lines(pages):
        if line.startswith("k) Conversion of foreign currencies"):
            in_k = True
            continue
        if not in_k:
            continue
        if line.startswith("l) "):
            break
        m = FX_LINE_RE.match(line)
        if m:
            started = True
            base = m.group("base") or base
            rows.append(
                {
                    "base_currency": base,
                    "quote_currency": m.group("currency"),
                    "currency_name": m.group("name").strip(),
                    "rate": parse_amount(m.group("rate")),
                    "rate_decimals": len(m.group("rate").split(".")[1]),
                    **_lineage(page, line_no, line),
                }
            )
        elif started:
            break
    return pd.DataFrame(rows)


POLICY_RE = re.compile(
    r"(?ms)^(?P<letter>[a-p])\) (?P<title>[^\n]+)\n(?P<body>.*?)(?=^[a-p]\) |^\d+\. |\Z)"
)


def parse_policies(pages: list[PageText]) -> pd.DataFrame:
    """Extract note 2 'Significant accounting policies' a) ... p)."""
    chunks = []
    for page in pages:
        body = [ln for ln in page.lines[3:] if not ln.startswith("as at ")]
        chunks.append((page.printed_page, "\n".join(body)))
    text = "\n".join(c[1] for c in chunks)
    start = text.find("2. Significant accounting policies")
    end = text.find("3. Remuneration")
    region = text[start : end if end > 0 else None]
    rows = []
    for m in POLICY_RE.finditer(region):
        title = m.group("title").strip()
        page = next((pg for pg, chunk in chunks if f"{m.group('letter')}) {title}" in chunk), None)
        rows.append(
            {
                "note": f"2 {m.group('letter')})",
                "title": title,
                "text": " ".join(m.group("body").split()),
                "page": page,
            }
        )
    return pd.DataFrame(rows)


# --- orchestration ----------------------------------------------------------
def extract_annual_report(
    pdf_path: Path, sub_fund: str, expected_pages: dict[str, tuple[int, ...]] | None = None
) -> ExtractionResult:
    pages = read_pages(pdf_path)
    warnings: list[str] = []

    sections = {
        "net_assets": find_section_pages(pages, sub_fund, "Statement of net assets"),
        "operations": find_section_pages(
            pages, sub_fund, "Statement of operations and other changes in net assets"
        ),
        "statistics": find_section_pages(pages, sub_fund, "Statistical information"),
        "investments": find_section_pages(
            pages, sub_fund, "Statement of investments and other net assets"
        ),
        "classification": find_section_pages(
            pages, sub_fund, "Industrial and geographical classification of investments"
        ),
    }
    for name, found in sections.items():
        if not found:
            raise ValueError(f"Section '{name}' for {sub_fund} not found in {pdf_path.name}")
        printed = tuple(p.printed_page for p in found)
        if expected_pages and name in expected_pages and printed != tuple(expected_pages[name]):
            warnings.append(
                f"Section {name} found on printed pages {printed}, expected {expected_pages[name]}"
            )

    notes_pages = [
        p
        for p in pages
        if p.lines[1:2] and p.lines[1].startswith("Notes to the financial statements")
    ]
    if expected_pages and "notes" in expected_pages:
        notes_pages = pages_by_printed_number(pages, expected_pages["notes"]) or notes_pages

    net_assets, share_classes, u1 = parse_net_assets(sections["net_assets"])
    operations, u2 = parse_operations(sections["operations"])
    tna_hist, nav_hist, moves, u3 = parse_statistics(sections["statistics"])
    holdings, subtotals, totals, u4 = parse_investments(sections["investments"])
    classification, u5 = parse_classification(sections["classification"])
    fx_rates = parse_fx_note(notes_pages)
    policies = parse_policies(notes_pages)

    unparsed = pd.DataFrame(
        u1 + u2 + u3 + u4 + u5, columns=["region", "page", "pdf_index", "line_no", "raw_line"]
    )
    if not unparsed.empty:
        warnings.append(f"{len(unparsed)} line(s) inside parsed regions matched no extraction rule")

    page_map = pd.DataFrame(
        [
            {
                "section": name,
                "printed_page": p.printed_page,
                "pdf_index": p.pdf_index,
                "header": " | ".join(p.header[1:3]),
            }
            for name, found in {**sections, "notes": notes_pages}.items()
            for p in found
        ]
    )
    for w in warnings:
        log.warning(w)
    return ExtractionResult(
        source_pdf=pdf_path,
        sub_fund=sub_fund,
        page_map=page_map,
        net_assets=net_assets,
        share_classes=share_classes,
        operations=operations,
        tna_history=tna_hist,
        nav_history=nav_hist,
        share_movements=moves,
        holdings=holdings,
        currency_subtotals=subtotals,
        portfolio_totals=totals,
        classification=classification,
        fx_rates=fx_rates,
        policies=policies,
        unparsed=unparsed,
        warnings=warnings,
    )
