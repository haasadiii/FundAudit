"""Excel audit workpaper (lead schedule + supporting schedules).

Layout follows the usual Big Four fund-audit binder convention: a lead sheet
with scope, sources, materiality and conclusions, then one tab per procedure,
an exceptions log, and a lineage tab tracing every figure to page/line of the
source PDF. Formatting is applied by column-name convention so new view
columns are formatted automatically.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from fundaudit.config import Config
from fundaudit.results import AuditResults

NAVY = "1F3864"
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14, color=NAVY)
SUBTITLE_FONT = Font(bold=True, size=11, color=NAVY)
THIN = Side(style="thin", color="D9D9D9")
STATUS_FILLS = {
    "green": PatternFill("solid", fgColor="E2EFDA"),
    "amber": PatternFill("solid", fgColor="FFF2CC"),
    "red": PatternFill("solid", fgColor="F8CBAD"),
    "grey": PatternFill("solid", fgColor="EDEDED"),
}
GREEN = {
    "PASS",
    "AGREED",
    "VERIFIED",
    "WITHIN_THRESHOLD",
    "CLEARLY_TRIVIAL",
    "BELOW_PERFORMANCE_MATERIALITY",
    "LOW",
    "RELIABLE",
    "PRIMARY",
    "Y",
}
AMBER = {
    "WITHIN_TOLERANCE",
    "VERIFIED_MANUAL",
    "CORROBORATED",
    "MEDIUM",
    "STALE_PRICE",
    "BELOW_OVERALL_MATERIALITY",
    "AGREED_SECONDARY_SOURCE",
    "WITHIN_TOLERANCE_SECONDARY_SOURCE",
    "SECONDARY",
    "WARN",
    "INFO",
    "ABOVE_CLEARLY_TRIVIAL",
    "DEALING_RANGE_ONLY",
}
RED = {
    "FAIL",
    "EXCEPTION",
    "BREACH",
    "REVIEW_REQUIRED",
    "UNMAPPED",
    "AMBIGUOUS",
    "INVALID_ISIN",
    "CURRENCY_MISMATCH",
    "MATERIAL",
    "HIGH",
    "NOT_CORROBORATED",
    "ABOVE_PERFORMANCE_MATERIALITY",
    "UNPARSED_LINE",
    "MISSING_IN_REPORT",
    "MISSING_IN_MAPPING",
    "EXCEPTION_SECONDARY_SOURCE",
    "SECONDARY_SOURCE_NOT_RELIABILITY_TESTED",
    "SECONDARY_PRICE_CARRIED_FORWARD",
}
GREY = {
    "NOT_VERIFIED",
    "NO_SOURCE_PRICE",
    "NOT_PERFORMED",
    "NO_ALTERNATIVE_EVIDENCE",
    "NOT_AVAILABLE",
    "NOT_RUN",
    "NO_PRIMARY_PRICE",
    "NONE",
    "NOT_DEMONSTRATED",
    "NO_SECONDARY_EVIDENCE",
}

VALUATION_COLUMNS = [
    "holding_id",
    "currency",
    "description",
    "isin",
    "yahoo_ticker",
    "exchange_mic",
    "quantity",
    "reported_mv_eur",
    "fund_fx_rate",
    "fund_implied_price_local",
    "price_date",
    "close_as_published",
    "split_factor_post_valuation",
    "independent_price_local",
    "price_diff_bp",
    "price_status",
    "ecb_rate",
    "independent_mv_eur",
    "valuation_diff_eur",
    "price_effect_eur",
    "fx_effect_eur",
    "volume",
    "stale_price_flag",
    "alternative_procedure_result",
    "discount_to_evidence",
    "evidence_type",
    "evidence_value",
    "evidence_source",
    "page",
    "line_no",
]
MAPPING_COLUMNS = [
    "holding_id",
    "currency",
    "description",
    "isin",
    "isin_checksum_valid",
    "isin_country",
    "domicile_iso2",
    "yahoo_ticker",
    "exchange_mic",
    "mapping_method",
    "fetch_status",
    "quote_currency_source",
    "expected_quote_currency",
    "quote_currency_consistent",
    "source_long_name",
    "name_similarity",
    "price_status",
    "price_diff_bp",
    "verification_status",
    "manual_review_note",
]

PROCEDURES = [
    (
        "P1",
        "Source integrity",
        "Download audited annual report from issuer; verify SHA-256 against pinned fingerprint",
        "Existence of evidence",
        "sources.py",
    ),
    (
        "P2",
        "Extraction completeness",
        "Parse statements p.20-25 and notes p.128-130; zero unparsed lines inside parsed regions",
        "Completeness / accuracy of data",
        "extract/statements.py, pdf_unparsed_lines",
    ),
    (
        "P3",
        "Control totals",
        "Agree securities MV, cost, cash, other net assets and NAV to targets three ways (statement, schedule, recomputation)",
        "Accuracy",
        "v_control_reconciliation",
    ),
    (
        "P4",
        "Casting & cross-casting",
        "Foot statements of net assets / operations / schedule; cross-cast NAV, shares and NAV per share across statements",
        "Accuracy / presentation",
        "v_casting_checks, v_pct_nav_recalc",
    ),
    (
        "P5",
        "Identifier mapping",
        "Map description -> ISIN -> Yahoo ticker; evidence via ISIN check digit, quote currency, issuer name similarity, price agreement; manual review where needed",
        "Existence / accuracy of reference data",
        "v_mapping_verification",
    ),
    (
        "P6",
        "Independent price testing",
        "Last available close on/before 30.06.2026 from Yahoo (unadjusted, split-reversed) vs fund-implied price",
        "Valuation",
        "v_independent_valuation",
    ),
    (
        "P7",
        "FX rate testing",
        "Fund closing rates (note 2 k) vs ECB euro reference rates; FX effect on exposure",
        "Valuation",
        "v_fx_comparison",
    ),
    (
        "P8",
        "Independent revaluation",
        "qty x independent price / ECB rate; decomposition into price and FX effect",
        "Valuation",
        "v_independent_valuation, v_valuation_summary",
    ),
    (
        "P9",
        "NAV recalculation",
        "Independent NAV; difference vs materiality and CSSF 24/856 tolerance threshold; NAV per share recalculation",
        "Valuation / accuracy",
        "v_nav_independent, v_nav_per_share",
    ),
    (
        "P10",
        "Classification",
        "Recalculate industrial and geographical breakdown (p.25) from holding attributes",
        "Presentation & disclosure",
        "v_classification_recon",
    ),
    (
        "P11",
        "Alternative procedures",
        "Where no independent close exists, corroborate fund price with documented evidence (offer consideration from the scheme RNS) — corroborative only",
        "Valuation",
        "ref_manual_evidence",
    ),
    (
        "P12",
        "Exceptions log",
        "Consolidate all non-passing items with materiality-based severity and follow-up action",
        "Reporting",
        "v_exceptions",
    ),
    (
        "P13",
        "Secondary vendor reliability",
        "Before relying on a secondary end-of-day vendor, compare its valuation-date close with the primary source for every other holding it covers",
        "Reliability of evidence (ISA 500)",
        "v_secondary_reliability",
    ),
    (
        "P14",
        "Secondary price evidence",
        "Holdings without a primary close: reliability-tested vendor close vs fund-implied price; bound the possible error with prices traded on the valuation date (Takeover Code Form 8 disclosures); fund price is never its own evidence",
        "Valuation",
        "v_alt_price_evidence, v_dealing_summary",
    ),
    (
        "P15",
        "NAV evidence bridge",
        "Reported NAV -> independent NAV (primary evidence, baseline) -> supplementary step for secondary evidence -> residual unverified and bounded misstatement",
        "Valuation",
        "v_nav_evidence_bridge",
    ),
    (
        "P16",
        "Independent re-performance",
        "Re-perform every key calculation in pure Python/decimal from raw files (no DuckDB, no shared helpers) and reconcile to the SQL results; second geometry-based PDF extraction",
        "Accuracy of the audit procedures themselves",
        "fundaudit.validation",
    ),
]


def _number_format(col: str) -> str | None:
    c = col.lower()
    if c == "date" or c.endswith("_date") or c.startswith("date_"):
        return "yyyy-mm-dd"
    if c in {
        "holding_no",
        "line_no",
        "page",
        "pdf_index",
        "holdings",
        "agreed",
        "within_tolerance",
        "exceptions",
        "not_verified",
        "exception_no",
        "unverified_holdings",
        "master_match_count",
        "rows_returned",
        "records",
    }:
        return "0"
    if c.endswith("_bp") or c == "diff_bp":
        return "#,##0.00"
    if "rel_diff" in c or c in {
        "coverage_pct",
        "class_weight",
        "nav_return_1y",
        "discount_to_evidence",
        "overall_pct",
        "unverified_pct_nav",
        "nav_error_threshold_rel",
    }:
        return "0.0000%"
    if c.endswith("_pct") or c.endswith("pct_points") or c == "pct_net_assets":
        return "0.0000"
    if "rate" in c and "date" not in c:
        return "0.0000000"
    if "misstatement" in c:
        return "#,##0.00;[Red]-#,##0.00"
    if (
        "price" in c
        or "close" in c
        or c == "evidence_value"
        or "nav_per_share" in c
        or c.startswith("dealing_range")
        or c.endswith("_vwap")
        or c.startswith("vwap")
        or c.startswith("range_")
        or c in {"value", "offer_consideration_local"}
    ):
        return "#,##0.0000"
    if c in {
        "quantity",
        "shares_outstanding",
        "opening_shares",
        "issued_shares",
        "redeemed_shares",
        "closing_shares",
    }:
        return "#,##0.0000"
    if c in {"volume"}:
        return "#,##0"
    if c.endswith("_eur") or c in {
        "computed",
        "reported",
        "difference",
        "tolerance",
        "amount_eur",
        "mv_eur",
    }:
        return "#,##0.00;[Red]-#,##0.00"
    if c in {"name_similarity", "split_factor_post_valuation"}:
        return "0.000"
    return None


def _status_fill(value) -> PatternFill | None:
    if not isinstance(value, str):
        return None
    token = value.split(" ")[0].strip()
    if token in RED:
        return STATUS_FILLS["red"]
    if token in AMBER:
        return STATUS_FILLS["amber"]
    if token in GREY:
        return STATUS_FILLS["grey"]
    if token in GREEN:
        return STATUS_FILLS["green"]
    return None


def _format_table(ws: Worksheet, df: pd.DataFrame, start_row: int = 1) -> None:
    for j, col in enumerate(df.columns, start=1):
        cell = ws.cell(row=start_row, column=j)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        fmt = _number_format(col)
        is_status = (
            col.endswith("status")
            or col.endswith("conclusion")
            or col
            in {
                "severity",
                "alternative_procedure_result",
                "materiality_assessment",
                "pricing_difference_assessment",
                "unverified_exposure_assessment",
                "assessment",
                "evidence_tier",
                "evidence_result",
                "included",
                "offer_test_result",
            }
        )
        width = max(
            10,
            min(60, max([len(str(col))] + [len(str(v)) for v in df[col].head(200).tolist()]) + 2),
        )
        ws.column_dimensions[get_column_letter(j)].width = width
        for i in range(len(df)):
            c = ws.cell(row=start_row + 1 + i, column=j)
            if fmt:
                c.number_format = fmt
            c.border = Border(bottom=THIN)
            if is_status:
                fill = _status_fill(c.value)
                if fill:
                    c.fill = fill
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    if len(df):
        ws.auto_filter.ref = (
            f"A{start_row}:{get_column_letter(len(df.columns))}{start_row + len(df)}"
        )


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if isinstance(out[col].dtype, pd.DatetimeTZDtype):
            out[col] = out[col].dt.tz_localize(None)
        if out[col].dtype == bool or str(out[col].dtype) == "boolean":
            out[col] = out[col].map({True: "Y", False: "N"})
    return out


def _write(
    writer: pd.ExcelWriter, name: str, df: pd.DataFrame, title: str, note: str | None = None
) -> None:
    df = _clean(df)
    start = 4
    df.to_excel(writer, sheet_name=name, index=False, startrow=start - 1)
    ws = writer.sheets[name]
    ws["A1"] = title
    ws["A1"].font = SUBTITLE_FONT
    if note:
        ws["A2"] = note
        ws["A2"].font = Font(italic=True, color="595959")
    _format_table(ws, df, start_row=start)


def _lead_sheet(ws: Worksheet, cfg: Config, results: AuditResults, run_id: str) -> None:
    h = results.headline()
    nav = results["nav"].iloc[0]
    ws["A1"] = "FundAudit — Valuation & NAV Testing Workpaper"
    ws["A1"].font = TITLE_FONT
    rows = [
        ("Client", cfg.client),
        ("Sub-fund", cfg.sub_fund),
        ("Valuation date", cfg.valuation_date.isoformat()),
        ("Financial period", f"{cfg.period_start.isoformat()} to {cfg.valuation_date.isoformat()}"),
        ("Fund type", cfg.fund_type),
        ("Run ID", run_id),
        ("Prepared by", "FundAudit automated pipeline"),
        ("Reviewed by", ""),
        ("Status", "Independent portfolio project — not an audit opinion"),
    ]
    r = 3
    for label, value in rows:
        ws.cell(row=r, column=1, value=label).font = Font(bold=True)
        ws.cell(row=r, column=2, value=value)
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Materiality").font = SUBTITLE_FONT
    r += 1
    for label, value in [
        ("Benchmark: total net assets (EUR)", h["reported_nav_eur"]),
        (
            f"Overall materiality ({cfg.materiality['overall_pct']:.2%} of NAV)",
            h["overall_materiality_eur"],
        ),
        (
            f"Performance materiality ({cfg.materiality['performance_pct_of_overall']:.0%} of OM)",
            h["performance_materiality_eur"],
        ),
        (
            f"Clearly trivial threshold ({cfg.materiality['clearly_trivial_pct_of_overall']:.0%} of OM)",
            h["clearly_trivial_eur"],
        ),
    ]:
        ws.cell(row=r, column=1, value=label)
        c = ws.cell(row=r, column=2, value=value)
        c.number_format = "#,##0.00"
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Key results").font = SUBTITLE_FONT
    r += 1
    pc = h["price_status_counts"]
    key = [
        (
            "Control totals agreed (3-way)",
            f"{h['controls_passed']}/{h['controls_total']}",
            "PASS" if h["controls_passed"] == h["controls_total"] else "FAIL",
        ),
        (
            "Casting & cross-casting checks",
            f"{h['casting_passed']}/{h['casting_total']}",
            "PASS" if h["casting_passed"] == h["casting_total"] else "FAIL",
        ),
        (
            "Holdings independently priced",
            f"{h['holdings'] - h['unverified_holdings']}/{h['holdings']} ({h['coverage_by_value']:.2%} of MV)",
            "PASS" if h["unverified_holdings"] == 0 else "NOT_VERIFIED",
        ),
        (
            "Price agreement (<= 10 bp)",
            f"{pc.get('AGREED', 0)} agreed, {pc.get('WITHIN_TOLERANCE', 0)} within tolerance, {pc.get('EXCEPTION', 0)} exceptions",
            "PASS" if pc.get("EXCEPTION", 0) == 0 else "EXCEPTION",
        ),
        ("Reported NAV (EUR)", h["reported_nav_eur"], None),
        ("Independent NAV (EUR)", h["independent_nav_eur"], None),
        ("NAV difference (EUR)", h["nav_diff_eur"], h["materiality_assessment"]),
        (
            "  of which price effect (EUR)",
            h["price_effect_eur"],
            h["pricing_difference_assessment"],
        ),
        ("  of which FX source effect ECB vs fund (EUR)", h["fx_effect_eur"], None),
        (
            "NAV difference vs CSSF 24/856 threshold",
            f"{h['nav_rel_diff']:.4%} vs {nav['nav_error_threshold_rel']:.2%}",
            h["nav_error_threshold_status"],
        ),
        (
            "Unverified securities (EUR)",
            h["unverified_securities_eur"],
            h["unverified_exposure_assessment"],
        ),
        (
            "NAV per share recalculation",
            f"{h['navps_recalc_passed']}/{h['share_classes']}",
            "PASS" if h["navps_recalc_passed"] == h["share_classes"] else "FAIL",
        ),
        (
            "Classification reconciliation",
            f"{h['classification_passed']}/{h['classification_total']}",
            "PASS" if h["classification_passed"] == h["classification_total"] else "FAIL",
        ),
        ("Exceptions / open items", f"{h['exceptions_total']} {h['exceptions_by_severity']}", None),
        (
            "Evidence tiers (holdings)",
            f"primary {h['evidence_tier_holdings']['PRIMARY']}, secondary {h['evidence_tier_holdings']['SECONDARY']}, none {h['evidence_tier_holdings']['NONE']}",
            None,
        ),
        (
            "Headline coverage counts primary evidence only",
            f"{h['coverage_primary_by_value']:.2%} primary; {h['coverage_secondary_by_value']:.2%} secondary (reported separately)",
            None,
        ),
        (
            "Secondary vendor reliability test",
            f"{h['secondary_vendor_agreed']}/{h['secondary_vendor_compared']} agree with primary source",
            h["secondary_vendor_reliability"],
        ),
        (
            "Independent NAV incl. secondary evidence (EUR)",
            h["independent_nav_incl_secondary_eur"],
            None,
        ),
        (
            "Bounded misstatement on secondary-evidence holdings (EUR, low / high)",
            " / ".join(
                f"{x:,.2f}" if x is not None else "n/a"
                for x in h["secondary_misstatement_range_eur"]
            ),
            None,
        ),
    ]
    if "validation" in results.frames:
        vc = results["validation"]["status"].value_counts().to_dict()
        key.append(
            (
                "Independent re-performance (no DuckDB)",
                ", ".join(f"{k} {v}" for k, v in sorted(vc.items())),
                "PASS" if vc.get("FAIL", 0) == 0 else "FAIL",
            )
        )
    for label, value, status in key:
        ws.cell(row=r, column=1, value=label)
        c = ws.cell(row=r, column=2, value=value)
        if isinstance(value, float):
            c.number_format = "#,##0.00;[Red]-#,##0.00"
        if status:
            s = ws.cell(row=r, column=3, value=status)
            fill = _status_fill(status)
            if fill:
                s.fill = fill
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Sources").font = SUBTITLE_FONT
    r += 1
    for _, src in results["sources"].iterrows():
        ws.cell(row=r, column=1, value=src["source"])
        ws.cell(row=r, column=2, value=src["url"])
        ws.cell(
            row=r,
            column=3,
            value=f"retrieved {src['retrieved_at_utc']} · sha256 {str(src['sha256'])[:16]}…",
        )
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Status legend").font = SUBTITLE_FONT
    r += 1
    for status, meaning in [
        ("PASS / AGREED", "Agrees within tolerance (price <= 10 bp; footing to the cent)"),
        (
            "WITHIN_TOLERANCE",
            "Difference between agree and exception thresholds — explained, no adjustment",
        ),
        ("EXCEPTION / FAIL", "Outside tolerance — follow-up required"),
        (
            "NOT_VERIFIED",
            "No independent evidence from primary source — alternative procedure required",
        ),
        (
            "AGREED_SECONDARY_SOURCE",
            "Agrees to a reliability-tested secondary source; open until confirmed on a licensed terminal",
        ),
        ("WARN", "Re-performance holds with a caveat — read the detail column"),
    ]:
        c = ws.cell(row=r, column=1, value=status)
        fill = _status_fill(status.split(" ")[0])
        if fill:
            c.fill = fill
        ws.cell(row=r, column=2, value=meaning)
        r += 1
    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 70
    ws.column_dimensions["C"].width = 42


def write_workpaper(cfg: Config, results: AuditResults, path: Path, run_id: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    val = results["valuation"]
    nav_t = results["nav"].T.reset_index()
    nav_t.columns = ["metric", "value"]
    lineage = results["holdings"][
        [
            "holding_id",
            "currency",
            "quantity",
            "description",
            "cost_eur",
            "market_value_eur",
            "pct_net_assets",
            "page",
            "pdf_index",
            "line_no",
            "raw_line",
        ]
    ]
    methodology = pd.DataFrame(
        PROCEDURES, columns=["ref", "procedure", "description", "assertion", "implementation"]
    )

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame().to_excel(writer, sheet_name="Lead")
        _lead_sheet(writer.sheets["Lead"], cfg, results, run_id)
        _write(
            writer,
            "1_Control_Totals",
            results["controls"],
            "1 · Control totals — three-way agreement",
            "Targets from engagement config vs statement of net assets (p.20), schedule of investments (p.24) and recomputation",
        )
        _write(
            writer,
            "2_Casting",
            results["casting"],
            "2 · Casting and cross-casting of the financial statements",
        )
        _write(
            writer,
            "3_Valuation",
            val[[c for c in VALUATION_COLUMNS if c in val.columns]],
            "3 · Independent price testing and revaluation (per holding)",
            "Independent price = Yahoo unadjusted close on/before 30.06.2026 (GBp x 0.01); independent MV at ECB reference rate",
        )
        alt = results.frames.get("alt_evidence")
        if alt is not None and not alt.empty:
            alt_t = alt.set_index("description").T.reset_index().rename(columns={"index": "metric"})
            _write(
                writer,
                "3b_Price_Evidence",
                alt_t,
                "3b · Secondary price evidence — holdings without a primary-source close",
                "Fund-implied price is the item tested, never evidence. Secondary vendor reliability-tested (3d); "
                "traded-price range from Takeover Code Form 8 disclosures (3c). Open until confirmed on Bloomberg / LSEG.",
            )
        if "dealing_disclosures" in results.frames:
            idx = results["dealing_disclosures_index"][
                ["announcement_id", "url", "published_date", "page_sha256"]
            ]
            dd = results["dealing_disclosures"].merge(idx, on="announcement_id", how="left")
            _write(
                writer,
                "3c_Dealing_Disclosures",
                dd,
                "3c · Dealings on the valuation date disclosed under the UK Takeover Code (RNS)",
                "Forms 8.3 (≥1% holders), 8.5 (exempt principal traders, highest/lowest price) and 8 (DD) (offeror); one row per dealing line",
            )
            _write(
                writer,
                "3d_Vendor_Reliability",
                results["secondary_reliability"],
                "3d · Secondary vendor reliability — valuation-date close vs primary source (other LSE holdings)",
            )
        _write(
            writer,
            "4_Valuation_Summary",
            results["valuation_summary"],
            "4 · Valuation summary by currency",
        )
        _write(
            writer,
            "5_FX",
            results["fx"],
            "5 · FX rates — fund closing rates (note 2 k) vs ECB euro reference rates",
        )
        _write(writer, "6_NAV", nav_t, "6 · Independent NAV recalculation")
        _write(
            writer,
            "6b_NAV_per_share",
            results["nav_per_share"],
            "6b · NAV per share recalculation by share class",
        )
        if "nav_bridge" in results.frames:
            _write(
                writer,
                "6c_NAV_Bridge",
                results["nav_bridge"],
                "6c · NAV evidence bridge",
                "Step 4 is the baseline independent NAV (primary evidence). Steps 5-7 are supplementary and do not replace it.",
            )
        _write(
            writer,
            "7_Mapping",
            results["mapping"][[c for c in MAPPING_COLUMNS if c in results["mapping"].columns]],
            "7 · Identifier / ticker mapping verification",
        )
        _write(
            writer,
            "8_Classification",
            results["classification"],
            "8 · Industrial & geographical classification (p.25)",
        )
        _write(
            writer,
            "9_Pct_NAV",
            results["pct_nav"],
            "9 · '% of total net assets' column recalculation",
            "Report footnote: minor differences may arise due to rounding in the calculation of percentages",
        )
        _write(writer, "10_Exceptions", results["exceptions"], "10 · Exceptions and open items log")
        _write(
            writer,
            "11_Lineage",
            lineage,
            "11 · Data lineage — each holding traced to printed page and line of the PDF",
        )
        _write(
            writer,
            "12_Policies",
            results["policies"],
            "12 · Accounting policies extracted from note 2",
        )
        _write(writer, "13_Methodology", methodology, "13 · Procedures performed")
        if "validation" in results.frames:
            _write(
                writer,
                "14_Independent_Validation",
                results["validation"],
                "14 · Independent re-performance of the methodology (pure Python, no DuckDB) reconciled to the SQL results",
            )
        if "corporate_events" in results.frames:
            _write(
                writer,
                "15_Corporate_Events",
                results["corporate_events"],
                "15 · Corporate-events register (identifier changes, takeover and delisting timeline)",
            )
        for ws in writer.book.worksheets:
            ws.sheet_view.showGridLines = False
    return path
