"""Parser for UK Takeover Code dealing disclosures (Forms 8.3, 8.5 and 8 (DD)).

During an offer period, anyone holding 1% or more of the offeree (Rule 8.3),
exempt principal traders (Rule 8.5) and the parties to the offer (Rule 8.1/8.4,
"Form 8 (DD)") must publicly disclose their dealings by 3.30 pm on the next
business day via a Regulatory Information Service (RNS). Each form states the
*date of dealing* and every purchase / sale with its *price per unit*.

For a security that was delisted after the valuation date these filings are
independent, regulator-mandated records of the prices at which the security
actually traded on the valuation date. They do not give the official closing
price, but they bound it: an auditor can measure how far the fund's price
could be from any traded price that day.

The parser works on the announcement text (HTML tags stripped, one cell per
line). It is deliberately conservative: rows whose price unit cannot be
determined are kept with ``price_unit = 'UNKNOWN'`` and excluded downstream.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

SIDE_RE = re.compile(r"^(purchases?|sales?|buy|sell)$", re.I)
MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}

# Date formats seen in RNS filings: 30/06/2026, 30.06.2026, 30-06-2026, 2026-06-30,
# 30 June 2026, 30th June 2026, 30-June-2026, 30-June- 2026, 30-Jun-26.
DATE_RE = re.compile(
    r"(?P<dmy>\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}\b)"
    r"|(?P<iso>\b\d{4}-\d{2}-\d{2}\b)"
    r"|(?P<text>\b\d{1,2}\s?(?:st|nd|rd|th)?[\s\-]+[A-Za-z]{3,9}[\s\-,]+\s*\d{2,4}\b)"
)
DEALING_LABEL_RE = re.compile(
    r"date (?:of dealing|dealing undertaken|position held/dealing undertaken|position held)", re.I
)
PRICE_TOKEN_RE = re.compile(
    r"^(?P<pre>GBP|GBX|GBp|£)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<post>GBP(?:/Share)?|GBX|GBp|p|pence|£)?$",
    re.I,
)


@dataclass
class Dealing:
    side: str
    quantity: Decimal | None
    price_high: Decimal | None
    price_low: Decimal | None
    price_unit: str  # GBP | UNKNOWN
    raw: str


@dataclass
class Disclosure:
    form_type: str
    discloser: str | None
    offeree: str | None
    dealing_date: date | None
    disclosure_date: date | None
    dealings: list[Dealing] = field(default_factory=list)
    parse_notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# text helpers
# ---------------------------------------------------------------------------
def html_to_lines(raw_html: str) -> list[str]:
    """Strip tags so that every table cell / paragraph becomes one line."""
    text = re.sub(r"(?is)<script.*?</script>|<style.*?</style>", " ", raw_html)
    text = re.sub(r"(?i)</(td|th)>", "\n", text)
    text = re.sub(r"(?i)</(tr|p|div|li|h\d)>|<br\s*/?>", "\n", text)
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"[  \t]+", " ", text)
    return [line.strip() for line in text.split("\n") if line.strip()]


def parse_date(text: str) -> date | None:
    m = DATE_RE.search(text)
    if not m:
        return None
    try:
        if m.group("iso"):
            return date.fromisoformat(m.group("iso"))
        if m.group("dmy"):
            d, mth, y = re.split(r"[/.\-]", m.group("dmy"))
            return date(int(y), int(mth), int(d))
        parts = re.split(
            r"[\s\-,]+", re.sub(r"(?<=\d)\s?(st|nd|rd|th)\b", "", m.group("text")).strip()
        )
        d, mon, y = int(parts[0]), MONTHS.get(parts[1][:3].lower()), int(parts[2])
        if mon is None:
            return None
        return date(y + 2000 if y < 100 else y, mon, d)
    except (ValueError, IndexError):
        return None


def _label_value_date(lines: list[str], label: re.Pattern, lookahead: int = 4) -> date | None:
    for i, line in enumerate(lines):
        if label.search(line):
            for candidate in lines[i : i + lookahead + 1]:
                if "latest practicable date" in candidate.lower():
                    continue  # instruction text inside the form template
                value = parse_date(candidate)
                if value:
                    return value
    return None


def parse_price(token: str, column_unit: str | None) -> tuple[Decimal | None, str]:
    """Return (price in GBP, unit) for a price cell; unit is 'UNKNOWN' if ambiguous."""
    m = PRICE_TOKEN_RE.match(token.strip())
    if not m:
        return None, "UNKNOWN"
    try:
        value = Decimal(m.group("num").replace(",", ""))
    except InvalidOperation:
        return None, "UNKNOWN"
    marker = m.group("post") or m.group("pre") or ""
    if marker == "GBp" or marker.lower() in ("gbx", "p", "pence"):
        return value / 100, "GBP"  # quoted in pence
    if marker.upper().startswith("GBP") or marker == "£":
        return value, "GBP"
    if column_unit == "gbx":
        return value / 100, "GBP"
    if column_unit == "gbp":
        return value, "GBP"
    return value, "UNKNOWN"


def _column_unit(header_lines: list[str]) -> str | None:
    header = " ".join(header_lines)
    if re.search(r"\((?:GBp|GBX|pence|p)\)", header):
        return "gbx"
    if re.search(r"\((?:GBP|£)\)|\bGBP\b", header):
        return "gbp"
    return None


# ---------------------------------------------------------------------------
# main parser
# ---------------------------------------------------------------------------
def parse_disclosure(lines: list[str]) -> Disclosure:
    start = next((i for i, l in enumerate(lines) if re.match(r"^FORM 8", l)), None)
    if start is None:
        start = next((i for i, l in enumerate(lines) if re.match(r"(?i)^form 8", l)), 0)
    body = lines[start:]
    form_type = body[0] if body else ""
    notes: list[str] = []

    discloser = None
    for i, line in enumerate(body[:80]):
        if len(line) < 90 and re.search(
            r"(?i)(full )?(name|identity) of (the )?(discloser|exempt principal trader|person making)",
            line,
        ):
            discloser = body[i + 1] if i + 1 < len(body) else None
            break
    offeree = None
    for i, line in enumerate(body[:80]):
        if re.search(r"(?i)name of offeror/offeree", line):
            nxt = [
                l for l in body[i + 1 : i + 4] if not l.lower().startswith("use a separate form")
            ]
            offeree = nxt[0] if nxt else None
            break

    dealing_date = _label_value_date(body, DEALING_LABEL_RE)
    disclosure_date = _label_value_date(body, re.compile(r"(?i)^date of disclosure"))
    if dealing_date is None:
        notes.append("dealing date not found")

    # Section "(a) Purchases and sales" up to the next lettered sub-section.
    try:
        s = next(
            i for i, l in enumerate(body) if re.search(r"(?i)^(\(a\)\s*)?purchases and sales\b", l)
        )
    except StopIteration:
        return Disclosure(
            form_type,
            discloser,
            offeree,
            dealing_date,
            disclosure_date,
            [],
            notes + ["no purchases-and-sales section"],
        )
    e = next((i for i in range(s + 1, len(body)) if re.match(r"(?i)^\(b\)", body[i])), len(body))
    section = body[s:e]
    first_side = next((i for i, l in enumerate(section) if SIDE_RE.match(l)), None)
    col_unit = _column_unit(section[: first_side if first_side is not None else len(section)])

    dealings: list[Dealing] = []
    i = 0
    while i < len(section):
        if not SIDE_RE.match(section[i]):
            i += 1
            continue
        side = "PURCHASE" if section[i].lower().startswith(("purchase", "buy")) else "SALE"
        cells: list[str] = []
        j = i + 1
        while (
            j < len(section)
            and len(cells) < 3
            and not SIDE_RE.match(section[j])
            and "ordinary" not in section[j].lower()
        ):
            cells.append(section[j])
            j += 1
        qty = None
        if cells and re.fullmatch(r"\d[\d,]*", cells[0]):
            qty = Decimal(cells[0].replace(",", ""))
        prices = [parse_price(c, col_unit) for c in cells[1:]]
        prices = [(p, u) for p, u in prices if p is not None]
        if prices:
            unit = "GBP" if all(u == "GBP" for _, u in prices) else "UNKNOWN"
            values = [p for p, _ in prices]
            dealings.append(
                Dealing(side, qty, max(values), min(values), unit, " | ".join([section[i], *cells]))
            )
        else:
            notes.append(f"row without price: {' | '.join([section[i], *cells])[:80]}")
        i = j
    return Disclosure(form_type, discloser, offeree, dealing_date, disclosure_date, dealings, notes)


def parse_disclosure_html(raw_html: str) -> Disclosure:
    return parse_disclosure(html_to_lines(raw_html))


def classify_form(title: str) -> str | None:
    """Map an announcement title to a disclosure type (None = not a dealing form)."""
    t = title.lower()
    if "8.5" in t:
        return "FORM_8_5"
    if "8 (dd)" in t or "8(dd)" in t:
        return "FORM_8_DD"
    if "8.3" in t:
        return "FORM_8_3"
    if "8 (opd)" in t or "8(opd)" in t:
        return "FORM_8_OPD"
    return None


def parse_listing_date(text: str) -> date | None:
    """Investegate listing dates look like '01 Jul 2026'."""
    try:
        return datetime.strptime(text.strip(), "%d %b %Y").date()
    except ValueError:
        return None
