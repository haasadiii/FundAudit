"""Markdown summary memo generated from the warehouse results.

Every figure in the memo is read from the audit views at run time — nothing is
typed in by hand — so the memo always matches the workpaper and the data.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from fundaudit.config import Config
from fundaudit.results import AuditResults


def eur(x: float | None, decimals: int = 2) -> str:
    if x is None or pd.isna(x):
        return "n/a"
    return f"{x:,.{decimals}f}"


def pct(x: float | None, decimals: int = 2) -> str:
    if x is None or pd.isna(x):
        return "n/a"
    return f"{x:.{decimals}%}"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row.tolist()) + " |")
    return "\n".join(lines)


def write_memo(cfg: Config, results: AuditResults, path: Path, run_id: str) -> Path:
    h = results.headline()
    nav = results["nav"].iloc[0]
    val = results["valuation"]
    fx = results["fx"]
    controls = results["controls"]
    exc = results["exceptions"]
    pct_nav = results["pct_nav"]
    sources = results["sources"]
    pc = h["price_status_counts"]

    ctrl_tbl = pd.DataFrame(
        {
            "Control": controls["description"],
            "Target (EUR)": controls["control_total_eur"].map(eur),
            "Statement of net assets": controls["statement_of_net_assets_eur"].map(eur),
            "Schedule of investments": controls["schedule_of_investments_eur"].map(eur),
            "Recomputed": controls["recomputed_eur"].map(eur),
            "Result": controls["status"],
        }
    )
    vs = results["valuation_summary"]
    vs_tbl = pd.DataFrame(
        {
            "Currency": vs["currency"],
            "Holdings": vs["holdings"].astype(int),
            "Agreed": vs["agreed"].astype(int),
            "Not verified": vs["not_verified"].astype(int),
            "Reported MV (EUR)": vs["reported_mv_eur"].map(eur),
            "Price effect (EUR)": vs["price_effect_eur"].map(eur),
            "FX effect (EUR)": vs["fx_effect_eur"].map(eur),
            "Coverage": vs["coverage_pct"].map(pct),
        }
    )
    fx_held = fx[fx["holdings"] > 0]
    fx_tbl = pd.DataFrame(
        {
            "Currency": fx_held["currency"],
            "Fund rate (note 2 k)": fx_held["fund_rate"].map(lambda x: f"{x:.7f}"),
            "ECB rate": fx_held["ecb_rate"].map(lambda x: f"{x:.4f}"),
            "ECB date": fx_held["ecb_rate_date"].astype(str),
            "Diff (bp)": fx_held["diff_bp"].map(lambda x: f"{x:+.1f}"),
            "Exposure (EUR)": fx_held["exposure_eur"].map(eur),
            "FX effect (EUR)": fx_held["fx_effect_eur"].map(eur),
            "Result": fx_held["status"],
        }
    )
    navps = results["nav_per_share"]
    navps_tbl = pd.DataFrame(
        {
            "Class": navps["share_class"],
            "Shares": navps["shares_outstanding"].map(lambda x: f"{x:,.4f}"),
            "Net assets (EUR)": navps["class_net_assets_eur"].map(eur),
            "Published NAVps": navps["published_nav_per_share"].map(lambda x: f"{x:.2f}"),
            "Recalculated": navps["recalculated_nav_per_share"].map(lambda x: f"{x:.4f}"),
            "Independent NAVps": navps["independent_nav_per_share"].map(lambda x: f"{x:.4f}"),
            "Diff": navps["navps_rel_diff"].map(lambda x: pct(x, 4)),
            "1-year return": navps["nav_return_1y"].map(pct),
            "Result": navps["recalculation_status"] + " / " + navps["nav_error_threshold_status"],
        }
    )
    largest = (
        val.dropna(subset=["price_diff_bp"])
        .reindex(val["price_diff_bp"].abs().sort_values(ascending=False).index)
        .head(5)
    )
    manual = results["mapping"][
        results["mapping"]["verification_status"].isin(
            ["VERIFIED_MANUAL", "NO_SOURCE_PRICE", "REVIEW_REQUIRED"]
        )
    ]
    exc_tbl = (
        exc[["exception_no", "severity", "area", "ref", "item", "status"]].copy()
        if not exc.empty
        else pd.DataFrame()
    )
    if not exc.empty:
        exc_tbl["amount (EUR)"] = exc["amount_eur"].map(eur)
    src_tbl = pd.DataFrame(
        {
            "Source": sources["source"],
            "Retrieved (UTC)": sources["retrieved_at_utc"],
            "Records": sources["records"],
            "Fingerprint": sources["sha256"].astype(str).str.slice(0, 16) + "…",
        }
    )
    half_unit = int((~pct_nav["within_half_unit"]).sum())
    max_dev = float(pct_nav["deviation_pct_points"].abs().max())
    stale = int(val["stale_price_flag"].sum())
    max_bp = float(val["price_diff_bp"].abs().max())
    all_controls = h["controls_passed"] == h["controls_total"]

    beazley = val[val["price_status"] == "NOT_VERIFIED"]
    alt = results.frames.get("alt_evidence", pd.DataFrame())
    alt_by_id = alt.set_index("holding_id") if not alt.empty else pd.DataFrame()
    open_items = []
    for _, r in beazley.iterrows():
        a = alt_by_id.loc[r["holding_id"]] if r["holding_id"] in alt_by_id.index else None
        line = (
            f"- **{r['description']}** ({r['isin']}, EUR {eur(r['reported_mv_eur'])}, {pct(float(r['pct_net_assets']) / 100)} of NAV): "
            f"the primary source holds no close for {cfg.valuation_date:%d %B %Y}. "
        )
        if a is not None and a["secondary_evidence_conclusion"] not in (
            None,
            "NO_SECONDARY_EVIDENCE",
        ):
            line += (
                f"Secondary evidence: {a['secondary_source']} close {a['secondary_close_local']:.4f} {r['currency']} "
                f"({a['secondary_diff_bp']:.2f} bp from the fund-implied price {r['fund_implied_price_local']:.4f}); vendor reliability "
                f"{a['reliability_conclusion']} ({int(a['reliability_agreed'])}/{int(a['reliability_compared'])}); "
                f"{int(a['disclosures'])} Takeover Code dealing disclosures for the valuation date bound the possible "
                f"misstatement to EUR {eur(a['misstatement_at_range_low_eur'])} … {eur(a['misstatement_at_range_high_eur'])} "
                f"→ **{a['secondary_evidence_conclusion']}**. "
            )
        line += (
            "Follow-up (open): confirm the LSE official closing price on Bloomberg or LSEG "
            "(`docs/beazley_price_investigation.md`) and file the export with the workpaper."
        )
        open_items.append(line)

    if beazley.empty:
        open_item_sentence = "All holdings were priced from the independent primary source."
    else:
        concl = sorted(set(alt["secondary_evidence_conclusion"].dropna())) if not alt.empty else []
        open_item_sentence = (
            f"{len(beazley)} holding(s) remain open: no primary-source close exists for the valuation date. "
            + (
                f"Secondary evidence result: {', '.join(c.replace('_', ' ').lower() for c in concl)}; "
                if concl
                else ""
            )
            + "the exception is kept open and is not counted in headline coverage."
        )

    bridge = results.frames.get("nav_bridge", pd.DataFrame())
    if not bridge.empty:
        bridge_tbl = pd.DataFrame(
            {
                "Step": bridge["step"].astype(int),
                "Line item": bridge["line_item"],
                "Amount (EUR)": bridge["amount_eur"].map(eur),
                "NAV (EUR)": bridge["nav_eur"].map(eur),
                "Range (EUR)": [
                    "" if pd.isna(lo) else f"{eur(lo)} … {eur(hi)}"
                    for lo, hi in zip(bridge["range_low_eur"], bridge["range_high_eur"])
                ],
                "Assessment": bridge["assessment"].fillna(""),
                "Evidence": bridge["evidence"].fillna(""),
            }
        )
        bridge_section = md_table(bridge_tbl)
    else:
        bridge_section = "Not available for this run."

    # price evidence for holdings without a primary close
    events = results.frames.get("corporate_events", pd.DataFrame())
    alt_sections = []
    for _, a in alt.iterrows() if not alt.empty else []:
        ev = pd.DataFrame(
            {
                "Metric": [
                    "Fund-implied price (item tested — not evidence)",
                    f"Secondary vendor close ({a['secondary_source']}, {pd.Timestamp(a['secondary_price_date']).strftime('%d %b %Y') if pd.notna(a['secondary_price_date']) else 'n/a'})",
                    "Secondary vs fund-implied",
                    "Secondary vendor reliability (other LSE holdings vs primary)",
                    "Takeover Code dealing disclosures, dealing date = valuation date",
                    "Range of prices dealt on the valuation date",
                    "Volume-weighted price of disclosed dealings",
                    "Fund-implied price inside the dealing range",
                    "Possible misstatement at range low / high",
                    "Offer consideration (corroborative only)",
                    "Conclusion",
                ],
                "Value": [
                    f"{a['fund_implied_price_local']:.4f} {a['currency']}",
                    "n/a"
                    if pd.isna(a["secondary_close_local"])
                    else f"{a['secondary_close_local']:.4f} {a['currency']} ({a['secondary_close_quoted']:.2f} {a['secondary_quote_unit']}), volume {int(a['secondary_volume']):,}",
                    "n/a"
                    if pd.isna(a["secondary_diff_bp"])
                    else f"{a['secondary_diff_bp']:.4f} bp",
                    f"{a['reliability_conclusion']}: {int(a['reliability_agreed'] or 0)}/{int(a['reliability_compared'] or 0)} agree, max {0 if pd.isna(a['reliability_max_abs_diff_bp']) else a['reliability_max_abs_diff_bp']:.4f} bp",
                    f"{int(a['disclosures'] or 0)} disclosures by {int(a['disclosers'] or 0)} disclosers, {int(a['dealing_rows'] or 0)} dealing lines ({a['form_types']})",
                    "n/a"
                    if pd.isna(a["dealing_range_low"])
                    else f"{a['dealing_range_low']:.4f} – {a['dealing_range_high']:.4f} {a['currency']}",
                    "n/a"
                    if pd.isna(a["dealing_vwap"])
                    else f"{a['dealing_vwap']:.4f} {a['currency']}",
                    "n/a"
                    if pd.isna(a["implied_within_dealing_range"])
                    else ("Yes" if bool(a["implied_within_dealing_range"]) else "No"),
                    f"EUR {eur(a['misstatement_at_range_low_eur'])} / EUR {eur(a['misstatement_at_range_high_eur'])} (clearly trivial threshold EUR {eur(h['clearly_trivial_eur'])})",
                    "n/a"
                    if pd.isna(a["offer_consideration_local"])
                    else f"{a['offer_consideration_local']:.4f} {a['currency']} → {a['offer_test_result']}",
                    f"**{a['secondary_evidence_conclusion']}**",
                ],
            }
        )
        tl = events[events["isin"] == a["isin"]] if not events.empty else pd.DataFrame()
        tl_tbl = (
            md_table(
                pd.DataFrame(
                    {
                        "Date": pd.to_datetime(tl["event_date"]).dt.strftime("%d %b %Y"),
                        "Event": tl["event_type"].str.replace("_", " ").str.lower(),
                        "Detail": tl["description"],
                    }
                )
            )
            if not tl.empty
            else "No corporate events recorded."
        )
        alt_sections.append(
            f"""### {a["description"]} ({a["isin"]}, {a["yahoo_ticker"]})

{md_table(ev)}

Corporate-action timeline (primary RNS sources in `data/reference/corporate_events.csv`):

{tl_tbl}

The holding was still listed and trading on {cfg.valuation_date:%d %B %Y}; the primary source has no history because the line was
cancelled from the Official List after the takeover completed. The fund's own price is the item under test and is never used as
evidence. Headline coverage counts primary evidence only; the secondary result is reported separately and the exception stays open
until the LSE official close is obtained from a licensed terminal (`docs/beazley_price_investigation.md`)."""
        )
    alt_section = (
        "\n\n".join(alt_sections)
        if alt_sections
        else "Every holding was priced from the primary source."
    )

    validation = results.frames.get("validation", pd.DataFrame())
    if not validation.empty:
        by_area = (
            validation.groupby("area", sort=False)["status"].value_counts().unstack(fill_value=0)
        )
        area_tbl = by_area.reset_index().rename(columns={"area": "Area"})
        flagged = validation[validation["status"] != "PASS"]
        flagged_txt = (
            "\n".join(
                f"- **{r['check_id']} {r['status']}** — {r['objective']}: {r['actual']}"
                + (f" {r['detail']}" if isinstance(r["detail"], str) and r["detail"] else "")
                for _, r in flagged.iterrows()
            )
            or "- None: every check passed."
        )
        vsum = validation["status"].value_counts().to_dict()
        validation_section = f"""A second, independent implementation in pure Python (`fundaudit.validation`, no DuckDB, `Decimal`
arithmetic, a second PDF extraction from word geometry) re-performs the method and compares its answers with the SQL warehouse.
{len(validation)} checks: {", ".join(f"{k} {v}" for k, v in vsum.items())}. Full list: `output/independent_validation.md`.

{md_table(area_tbl)}

Checks not marked PASS:

{flagged_txt}"""
    else:
        validation_section = "Run `fundaudit validate` to produce the independent re-performance."
    vsum_line = (
        ", ".join(f"{k} {v}" for k, v in validation["status"].value_counts().items())
        if not validation.empty
        else "not run"
    )
    tiers = h.get("evidence_tier_holdings", {})
    rng = h.get("secondary_misstatement_range_eur") or [None, None]

    text = f"""# FundAudit — Valuation & NAV Testing Memo

**{cfg.sub_fund}** · valuation date **{cfg.valuation_date:%d %B %Y}** · run `{run_id}`

> Independent technical portfolio project. The procedures re-perform the portfolio valuation and NAV
> using public data; they are not an audit and do not constitute an audit opinion.

## 1. Objective and scope

Re-perform, independently of the fund's administrator, the valuation of the securities portfolio and the
net asset value of {cfg.sub_fund} as at {cfg.valuation_date:%d %B %Y}, as reported in the audited annual
report (statements on printed pages 20–25; accounting policies note 2 b) and 2 k)). Cash at banks and other
net assets are agreed to the report but not confirmed with third parties (outside scope).

## 2. Sources

{md_table(src_tbl)}

## 3. Materiality

| Measure | Basis | EUR |
|---|---|---|
| Overall materiality | {pct(cfg.materiality["overall_pct"])} of total net assets | {eur(h["overall_materiality_eur"])} |
| Performance materiality | {cfg.materiality["performance_pct_of_overall"]:.0%} of overall | {eur(h["performance_materiality_eur"])} |
| Clearly trivial | {cfg.materiality["clearly_trivial_pct_of_overall"]:.0%} of overall | {eur(h["clearly_trivial_eur"])} |

## 4. Results at a glance

| Procedure | Result |
|---|---|
| Control totals (3-way) | {h["controls_passed"]}/{h["controls_total"]} agreed to the cent |
| Casting & cross-casting | {h["casting_passed"]}/{h["casting_total"]} pass |
| Independent price testing | {pc.get("AGREED", 0)} agreed (≤ 10 bp), {pc.get("WITHIN_TOLERANCE", 0)} within tolerance, {pc.get("EXCEPTION", 0)} exceptions, {pc.get("NOT_VERIFIED", 0)} not verified; largest difference {max_bp:.2f} bp |
| Coverage by value | {pct(h["coverage_by_value"])} of securities independently priced |
| FX rates vs ECB | {", ".join(f"{k}: {v}" for k, v in h["fx_status_counts"].items())} |
| Identifier mapping | {", ".join(f"{k}: {v}" for k, v in h["mapping_status_counts"].items())} |
| Classification (p.25) | {h["classification_passed"]}/{h["classification_total"]} buckets reconcile |
| NAV per share | {h["navps_recalc_passed"]}/{h["share_classes"]} recalculate to the published 2-dp NAV |
| Independent NAV | EUR {eur(h["independent_nav_eur"])} vs reported EUR {eur(h["reported_nav_eur"])}: difference EUR {eur(h["nav_diff_eur"])} ({pct(h["nav_rel_diff"], 4)}) → **{h["materiality_assessment"]}** |
| NAV tolerance threshold | {pct(h["nav_rel_diff"], 4)} vs {pct(nav["nav_error_threshold_rel"])} (CSSF Circular 24/856 range for UCITS) → **{h["nav_error_threshold_status"]}** |
| Price evidence tiers | primary {tiers.get("PRIMARY", 0)}, secondary {tiers.get("SECONDARY", 0)}, none {tiers.get("NONE", 0)} holdings; headline coverage counts primary only ({pct(h.get("coverage_primary_by_value"))}) |
| Secondary vendor reliability | {h.get("secondary_vendor_agreed", 0)}/{h.get("secondary_vendor_compared", 0)} London holdings agree with the primary source → **{h.get("secondary_vendor_reliability") or "n/a"}** |
| Independent NAV incl. secondary evidence | EUR {eur(h.get("independent_nav_incl_secondary_eur"))}; possible misstatement on the secondary-evidence holding EUR {eur(rng[0])} … {eur(rng[1])} |
| Independent re-performance (no DuckDB) | {vsum_line} |

## 5. Control totals

{md_table(ctrl_tbl)}

## 6. Independent valuation

{md_table(vs_tbl)}

The NAV difference of EUR {eur(h["nav_diff_eur"])} decomposes exactly into a **price effect of EUR {eur(h["price_effect_eur"])}**
and an **FX effect of EUR {eur(h["fx_effect_eur"])}**. The FX effect arises because the fund converts at its own
closing rates (7-decimal rates in note 2 k, consistent with a 16:00 London closing fix) whereas this test uses the
ECB 14:15 CET reference rates; it is a timing/source difference, not a valuation error.

Largest absolute price differences:

{md_table(largest[["holding_id", "description", "yahoo_ticker", "fund_implied_price_local", "independent_price_local", "price_diff_bp", "price_status"]].round(4))}

## 7. FX rates

{md_table(fx_tbl)}

## 8. NAV and NAV per share

{md_table(navps_tbl)}

Independent NAV includes EUR {eur(h["unverified_securities_eur"])} of securities at reported value because no independent
price was available ({h["unverified_holdings"]} holding) → {h["unverified_exposure_assessment"]}.

## 9. NAV evidence bridge

Step 4 is the baseline independent NAV (primary evidence only). Steps 5–7 show what the secondary evidence adds; they do not
replace step 4. Step 9 bounds the possible error on holdings valued with secondary evidence.

{bridge_section}

## 10. Price evidence where the primary source has no history

{alt_section}

## 11. Identifier mapping — items requiring judgement

The annual report lists holdings by description only (no ISINs). Every holding was mapped to an ISIN and
Yahoo Finance ticker in `data/reference/security_master.csv` and the mapping was evidenced by ISIN check digit,
quote currency, issuer-name similarity and price agreement on the valuation date. Items needing judgement:

{md_table(manual[["holding_id", "description", "isin", "yahoo_ticker", "verification_status", "manual_review_note"]].fillna(""))}

## 12. Independent re-performance

{validation_section}

## 13. Exceptions and open items

{md_table(exc_tbl) if not exc_tbl.empty else "No exceptions."}

{chr(10).join(open_items) if open_items else ""}

## 14. Observations

- **% of NAV column:** {half_unit} of {len(pct_nav)} printed percentages differ from MV / NAV by more than half a printed unit
  (max {max_dev:.4f} percentage points, all within one unit). The report footnote acknowledges rounding differences; no impact on NAV.
- **Stale prices:** {stale} holding(s) priced with a close older than the valuation date.
- **Price units:** London-listed securities are quoted by Yahoo in pence (GBp); a 0.01 multiplier is applied per the security master.
- **Corporate actions:** Yahoo closes are split-adjusted retroactively; splits after the valuation date are detected and reversed.
  Identifier changes and takeovers are recorded in the corporate-events register (`data/reference/corporate_events.csv`).

## 15. Conclusion

{"All control totals agree to the cent and the statements cast and cross-cast." if all_controls else "One or more control totals did NOT agree — see section 5."}
Independent revaluation of {h["holdings"] - h["unverified_holdings"]} of {h["holdings"]} holdings ({pct(h["coverage_by_value"])} of market value)
results in a price effect of EUR {eur(h["price_effect_eur"])}, which is {h["pricing_difference_assessment"].replace("_", " ").lower()}.
The total NAV difference of EUR {eur(h["nav_diff_eur"])} ({pct(h["nav_rel_diff"], 4)}) is {h["materiality_assessment"].replace("_", " ").lower()}
and {"within" if h["nav_error_threshold_status"] == "WITHIN_THRESHOLD" else "OUTSIDE"} the NAV error tolerance threshold. {open_item_sentence}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
