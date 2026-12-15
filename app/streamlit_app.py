"""FundAudit dashboard — LUXFUNDS Equity Europe valuation & NAV testing.

Run:  streamlit run app/streamlit_app.py
Reads the DuckDB warehouse produced by `fundaudit run` (read-only).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fundaudit.config import load_config  # noqa: E402
from fundaudit.results import load_results  # noqa: E402

# --- palette (reference instance: slot 1 + chrome; single-series charts only) ---
SERIES_1 = "#257de0"
INK_SECONDARY = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
BAND_AGREE = "#e2efda"
BAND_TOLERANCE = "#fff2cc"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

STATUS_ICON = {
    "PASS": "✓",
    "AGREED": "✓",
    "VERIFIED": "✓",
    "WITHIN_THRESHOLD": "✓",
    "CLEARLY_TRIVIAL": "✓",
    "CORROBORATED": "✓",
    "WITHIN_TOLERANCE": "△",
    "VERIFIED_MANUAL": "△",
    "MEDIUM": "△",
    "LOW": "·",
    "FAIL": "✕",
    "EXCEPTION": "✕",
    "BREACH": "✕",
    "HIGH": "✕",
    "REVIEW_REQUIRED": "✕",
    "UNMAPPED": "✕",
    "NOT_VERIFIED": "○",
    "NO_SOURCE_PRICE": "○",
    "NOT_PERFORMED": "○",
    "ABOVE_PERFORMANCE_MATERIALITY": "!",
    # v2 evidence hierarchy & independent re-performance
    "RELIABLE": "✓",
    "PRIMARY": "✓",
    "BELOW_PERFORMANCE_MATERIALITY": "✓",
    "AGREED_SECONDARY_SOURCE": "△",
    "WITHIN_TOLERANCE_SECONDARY_SOURCE": "△",
    "SECONDARY": "△",
    "WARN": "△",
    "DEALING_RANGE_ONLY": "△",
    "EXCEPTION_SECONDARY_SOURCE": "✕",
    "NOT_RELIABLE": "✕",
    "DISAGREED": "✕",
    "NONE": "○",
    "NO_PRIMARY_PRICE": "○",
    "NOT_AVAILABLE": "○",
    "NO_SECONDARY_EVIDENCE": "○",
    "INSUFFICIENT_SAMPLE": "○",
}

st.set_page_config(page_title="FundAudit · LUXFUNDS Equity Europe", page_icon="📊", layout="wide")


def badge(status: str | None) -> str:
    if status is None or (isinstance(status, float) and pd.isna(status)):
        return ""
    head = str(status).split(" ")[0]
    return f"{STATUS_ICON.get(head, '•')} {status}"


def with_badges(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    for c in cols:
        if c in out:
            out[c] = out[c].map(badge)
    return out


def eur(x: float) -> str:
    return f"EUR {x:,.2f}"


def styled(chart):
    """Recessive chrome: hairline grid, secondary-ink axes, no view border."""
    return (
        chart.configure_axis(
            labelColor=INK_SECONDARY,
            titleColor=INK_SECONDARY,
            gridColor=GRID,
            domainColor=AXIS,
            tickColor=AXIS,
            labelFont=FONT,
            titleFont=FONT,
            labelFontSize=11,
            titleFontSize=11,
            titleFontWeight="normal",
        )
        .configure_view(strokeWidth=0)
        .configure_text(font=FONT)
    )


@st.cache_data(show_spinner=False)
def load(db_path: str, mtime: float):
    res = load_results(Path(db_path))
    frames = {}
    for name, df in res.frames.items():
        df = df.copy()
        for col in df.columns:  # show calendar dates without a midnight timestamp
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].dt.date
        frames[name] = df
    return frames, res.headline()


cfg = load_config()
db_file = cfg.warehouse
if not db_file.exists():
    st.error("Warehouse not found. Run `python -m fundaudit run` (or `--offline`) first.")
    st.stop()

frames, h = load(str(db_file), db_file.stat().st_mtime)
manifest_path = cfg.output_dir / "run_manifest.json"
manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
tol = cfg.tolerances

# --- header -------------------------------------------------------------------
st.title("FundAudit — Valuation & NAV Testing")
st.caption(
    f"{cfg.sub_fund} · valuation date {cfg.valuation_date:%d %B %Y} · run {manifest.get('run_id', 'n/a')} "
    f"({manifest.get('mode', 'n/a')}) · independent portfolio project, not an audit opinion"
)

with st.sidebar:
    st.subheader("Engagement")
    st.markdown(
        f"**Client:** {cfg.client}  \n**Sub-fund:** {cfg.sub_fund}  \n**Type:** {cfg.fund_type}  \n"
        f"**Period:** {cfg.period_start:%d.%m.%Y} – {cfg.valuation_date:%d.%m.%Y}"
    )
    st.subheader("Materiality")
    st.markdown(
        f"Overall ({cfg.materiality['overall_pct']:.2%} NAV): **{eur(h['overall_materiality_eur'])}**  \n"
        f"Performance ({cfg.materiality['performance_pct_of_overall']:.0%}): **{eur(h['performance_materiality_eur'])}**  \n"
        f"Clearly trivial ({cfg.materiality['clearly_trivial_pct_of_overall']:.0%}): **{eur(h['clearly_trivial_eur'])}**"
    )
    st.subheader("Sources")
    for _, s in frames["sources"].iterrows():
        st.markdown(
            f"**{s['source']}**  \n{s['mode']} · {s['retrieved_at_utc']}  \n`{str(s['sha256'])[:20]}…`"
        )
    st.subheader("Deliverables")
    for path in sorted(cfg.output_dir.glob("*")):
        if path.suffix in {".xlsx", ".md", ".csv", ".json"}:
            st.download_button(path.name, path.read_bytes(), file_name=path.name, key=path.name)

# --- KPI tiles ------------------------------------------------------------------
k = st.columns(5)
k[0].metric("Reported NAV", f"€{h['reported_nav_eur'] / 1e6:,.3f}m")
k[1].metric(
    "Independent NAV",
    f"€{h['independent_nav_eur'] / 1e6:,.3f}m",
    f"{h['nav_rel_diff']:+.4%}",
    delta_color="off",
    delta_arrow="off",
)
k[2].metric(
    "Price effect",
    f"€{h['price_effect_eur']:,.2f}",
    badge(h["pricing_difference_assessment"]),
    delta_color="off",
    delta_arrow="off",
)
k[3].metric(
    "FX source effect (ECB vs fund)",
    f"€{h['fx_effect_eur']:,.0f}",
    "timing difference",
    delta_color="off",
    delta_arrow="off",
)
k[4].metric(
    "Coverage by value (primary)",
    f"{h['coverage_primary_by_value']:.2%}",
    f"+{h['evidence_tier_holdings'].get('SECONDARY', 0)} secondary (open)",
    delta_color="off",
    delta_arrow="off",
)

validation_csv = cfg.output_dir / "independent_validation.csv"
validation = pd.read_csv(validation_csv) if validation_csv.exists() else pd.DataFrame()

(
    tab_overview,
    tab_price,
    tab_evidence,
    tab_fx,
    tab_nav,
    tab_map,
    tab_class,
    tab_exc,
    tab_valid,
    tab_lineage,
    tab_method,
) = st.tabs(
    [
        "Overview",
        "Price testing",
        "Price evidence (Beazley)",
        "FX rates",
        "NAV",
        "Mapping",
        "Classification",
        "Exceptions",
        "Independent validation",
        "Lineage",
        "Methodology",
    ]
)

# --- overview -----------------------------------------------------------------
with tab_overview:
    pc = h["price_status_counts"]
    summary = pd.DataFrame(
        [
            (
                "Control totals (3-way)",
                f"{h['controls_passed']}/{h['controls_total']}",
                "PASS" if h["controls_passed"] == h["controls_total"] else "FAIL",
            ),
            (
                "Casting & cross-casting",
                f"{h['casting_passed']}/{h['casting_total']}",
                "PASS" if h["casting_passed"] == h["casting_total"] else "FAIL",
            ),
            (
                "Price testing",
                f"{pc.get('AGREED', 0)} agreed · {pc.get('EXCEPTION', 0)} exceptions · {pc.get('NOT_VERIFIED', 0)} not verified",
                "PASS" if not pc.get("EXCEPTION") else "EXCEPTION",
            ),
            (
                "FX rates vs ECB",
                ", ".join(f"{k}: {v}" for k, v in h["fx_status_counts"].items()),
                "PASS" if "EXCEPTION" not in h["fx_status_counts"] else "EXCEPTION",
            ),
            (
                "NAV difference",
                f"{eur(h['nav_diff_eur'])} ({h['nav_rel_diff']:+.4%})",
                h["materiality_assessment"],
            ),
            (
                "NAV error threshold (CSSF 24/856)",
                f"{h['nav_rel_diff']:+.4%} vs ±{tol['nav_error_threshold_rel']:.2%}",
                h["nav_error_threshold_status"],
            ),
            (
                "NAV per share recalculation",
                f"{h['navps_recalc_passed']}/{h['share_classes']}",
                "PASS" if h["navps_recalc_passed"] == h["share_classes"] else "FAIL",
            ),
            (
                "Identifier mapping",
                ", ".join(f"{k}: {v}" for k, v in h["mapping_status_counts"].items()),
                "PASS",
            ),
            (
                "Classification (p.25)",
                f"{h['classification_passed']}/{h['classification_total']}",
                "PASS" if h["classification_passed"] == h["classification_total"] else "FAIL",
            ),
            (
                "Unverified securities",
                f"{eur(h['unverified_securities_eur'])} ({h['unverified_holdings']} holding)",
                h["unverified_exposure_assessment"],
            ),
            (
                "Secondary vendor reliability",
                f"{h['secondary_vendor_agreed']}/{h['secondary_vendor_compared']} agree with primary",
                h["secondary_vendor_reliability"] or "NOT_AVAILABLE",
            ),
            (
                "Bounded misstatement (Form 8 range)",
                " … ".join(eur(x) for x in h["secondary_misstatement_range_eur"])
                if None not in h["secondary_misstatement_range_eur"]
                else "n/a",
                "CLEARLY_TRIVIAL"
                if None not in h["secondary_misstatement_range_eur"]
                and max(abs(x) for x in h["secondary_misstatement_range_eur"])
                <= h["clearly_trivial_eur"]
                else "NOT_AVAILABLE",
            ),
            (
                "Independent re-performance",
                ", ".join(f"{k} {v}" for k, v in validation["status"].value_counts().items())
                if not validation.empty
                else "not run",
                ("FAIL" if (validation["status"] == "FAIL").any() else "PASS")
                if not validation.empty
                else "NOT_PERFORMED",
            ),
        ],
        columns=["Procedure", "Result", "Status"],
    )
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Results at a glance")
        st.dataframe(with_badges(summary, ["Status"]), hide_index=True, width="stretch")
        st.subheader("Control totals — three-way agreement")
        ctrl = frames["controls"][
            [
                "control_id",
                "description",
                "control_total_eur",
                "statement_of_net_assets_eur",
                "schedule_of_investments_eur",
                "recomputed_eur",
                "max_abs_diff_eur",
                "status",
            ]
        ]
        st.dataframe(
            with_badges(ctrl, ["status"]),
            hide_index=True,
            width="stretch",
            column_config={
                c: st.column_config.NumberColumn(format="%.2f")
                for c in ctrl.columns
                if c.endswith("_eur")
            },
        )
    with right:
        st.subheader("Exposure by currency")
        exp = (
            frames["valuation"]
            .assign(mv=lambda d: d["reported_mv_eur"].astype(float))
            .groupby("currency", as_index=False)["mv"]
            .sum()
        )
        exp["share"] = exp["mv"] / exp["mv"].sum()
        exp["mv_m"] = exp["mv"] / 1e6
        bars = (
            alt.Chart(exp)
            .mark_bar(color=SERIES_1, cornerRadiusEnd=4, height=18)
            .encode(
                x=alt.X("mv_m:Q", title="Market value (EUR m)"),
                y=alt.Y("currency:N", sort="-x", title=None),
                tooltip=[
                    alt.Tooltip("currency:N", title="Currency"),
                    alt.Tooltip("mv:Q", title="MV (EUR)", format=",.2f"),
                    alt.Tooltip("share:Q", title="Share", format=".2%"),
                ],
            )
        )
        labels = (
            alt.Chart(exp)
            .mark_text(align="left", dx=4, color=INK_SECONDARY, fontSize=11)
            .encode(
                x="mv_m:Q", y=alt.Y("currency:N", sort="-x"), text=alt.Text("share:Q", format=".1%")
            )
        )
        st.altair_chart(styled((bars + labels).properties(height=220)), width="stretch")
        st.caption("Table view")
        st.dataframe(
            exp[["currency", "mv", "share"]].sort_values("mv", ascending=False),
            hide_index=True,
            width="stretch",
            column_config={
                "mv": st.column_config.NumberColumn("MV (EUR)", format="%.2f"),
                "share": st.column_config.NumberColumn("Share", format="%.4f"),
            },
        )
    st.subheader("Casting & cross-casting")
    st.dataframe(with_badges(frames["casting"], ["status"]), hide_index=True, width="stretch")

# --- price testing --------------------------------------------------------------
with tab_price:
    val = frames["valuation"].copy()
    f1, f2 = st.columns(2)
    ccys = f1.multiselect(
        "Currency", sorted(val["currency"].unique()), default=sorted(val["currency"].unique())
    )
    statuses = f2.multiselect(
        "Status", sorted(val["price_status"].unique()), default=sorted(val["price_status"].unique())
    )
    view = val[val["currency"].isin(ccys) & val["price_status"].isin(statuses)]
    plotted = view.dropna(subset=["price_diff_bp"])
    st.subheader("Independent close vs fund-implied price (basis points)")
    st.caption(
        f"Green band = agreed (±{tol['price_agree_rel'] * 1e4:.0f} bp); amber = within tolerance (±{tol['price_exception_rel'] * 1e4:.0f} bp). "
        f"{len(view) - len(plotted)} holding(s) without an independent price are listed in the table only."
    )
    if not plotted.empty:
        lim = max(
            tol["price_exception_rel"] * 1e4 * 1.2,
            float(plotted["price_diff_bp"].abs().max()) * 1.1,
        )
        bands = pd.DataFrame(
            [
                {
                    "x0": -tol["price_exception_rel"] * 1e4,
                    "x1": tol["price_exception_rel"] * 1e4,
                    "fill": BAND_TOLERANCE,
                },
                {
                    "x0": -tol["price_agree_rel"] * 1e4,
                    "x1": tol["price_agree_rel"] * 1e4,
                    "fill": BAND_AGREE,
                },
            ]
        )
        band = (
            alt.Chart(bands)
            .mark_rect(opacity=1)
            .encode(
                x=alt.X("x0:Q", scale=alt.Scale(domain=[-lim, lim], nice=False)),
                x2="x1:Q",
                color=alt.Color("fill:N", scale=None, legend=None),
            )
        )
        zero = (
            alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=AXIS, strokeWidth=1).encode(x="x:Q")
        )
        dots = (
            alt.Chart(plotted)
            .mark_circle(color=SERIES_1, size=70, opacity=1, stroke="#ffffff", strokeWidth=2)
            .encode(
                x=alt.X(
                    "price_diff_bp:Q",
                    title="Price difference (bp)",
                    scale=alt.Scale(domain=[-lim, lim], nice=False),
                    axis=alt.Axis(values=list(range(-50, 51, 10))),
                ),
                y=alt.Y(
                    "description:N",
                    sort=alt.EncodingSortField("reported_mv_eur", order="descending"),
                    title=None,
                    axis=alt.Axis(labelLimit=220),
                ),
                tooltip=[
                    alt.Tooltip("description:N", title="Holding"),
                    alt.Tooltip("yahoo_ticker:N", title="Ticker"),
                    alt.Tooltip(
                        "fund_implied_price_local:Q", title="Fund-implied price", format=",.4f"
                    ),
                    alt.Tooltip(
                        "independent_price_local:Q", title="Independent close", format=",.4f"
                    ),
                    alt.Tooltip("price_diff_bp:Q", title="Diff (bp)", format="+.4f"),
                    alt.Tooltip("price_status:N", title="Status"),
                ],
            )
        )
        chart = (band + zero + dots).properties(height=max(300, 16 * len(plotted)))
        st.altair_chart(styled(chart), width="stretch")
    cols = [
        "holding_id",
        "currency",
        "description",
        "yahoo_ticker",
        "quantity",
        "reported_mv_eur",
        "fund_implied_price_local",
        "independent_price_local",
        "price_date",
        "price_diff_bp",
        "price_status",
        "ecb_rate",
        "independent_mv_eur",
        "price_effect_eur",
        "fx_effect_eur",
        "alternative_procedure_result",
        "page",
        "line_no",
    ]
    st.caption("Table view")
    st.dataframe(
        with_badges(view[cols], ["price_status", "alternative_procedure_result"]),
        hide_index=True,
        width="stretch",
        column_config={"price_diff_bp": st.column_config.NumberColumn(format="%.4f")},
    )
    st.subheader("Valuation summary by currency")
    st.dataframe(frames["valuation_summary"], hide_index=True, width="stretch")

# --- price evidence where the primary source has no history ------------------------
with tab_evidence:
    alt_ev = frames["alt_evidence"]
    if alt_ev.empty:
        st.success("Every holding was priced from the primary source.")
    for _, a in alt_ev.iterrows():
        st.subheader(f"{a['description']} · {a['isin']} · {a['yahoo_ticker']}")
        st.caption(
            "The primary source (Yahoo Finance) holds no June 2026 history for this line: it was cancelled from the LSE after Zurich's takeover. "
            "The fund's own price is the item under test and is never used as evidence; headline coverage counts primary evidence only."
        )
        e = st.columns(4)
        e[0].metric(
            "Fund-implied price (tested)", f"{a['fund_implied_price_local']:.4f} {a['currency']}"
        )
        e[1].metric(
            f"{a['secondary_source']} close",
            "n/a"
            if pd.isna(a["secondary_close_local"])
            else f"{a['secondary_close_local']:.4f} {a['currency']}",
            "n/a" if pd.isna(a["secondary_diff_bp"]) else f"{a['secondary_diff_bp']:+.4f} bp",
            delta_color="off",
            delta_arrow="off",
        )
        e[2].metric(
            "Vendor reliability",
            f"{int(a['reliability_agreed'] or 0)}/{int(a['reliability_compared'] or 0)}",
            badge(a["reliability_conclusion"]),
            delta_color="off",
            delta_arrow="off",
        )
        e[3].metric(
            "Possible misstatement",
            "n/a"
            if pd.isna(a["misstatement_at_range_low_eur"])
            else f"€{a['misstatement_at_range_low_eur']:,.0f} … €{a['misstatement_at_range_high_eur']:,.0f}",
            badge(a["secondary_evidence_conclusion"]),
            delta_color="off",
            delta_arrow="off",
        )

        dd = frames["dealing_disclosures"]
        dd = dd[(dd["pdf_description"] == a["description"]) & (dd["currency"] == a["currency"])]
        if not dd.empty:
            st.subheader("Prices dealt on the valuation date (Takeover Code Form 8 disclosures)")
            st.caption(
                f"Each dot is one disclosed dealing line ({len(dd)} lines, {int(a['disclosures'])} disclosures). "
                "Vertical rules: the fund-implied price under test and the secondary vendor close."
            )
            pts = dd.assign(
                price=dd[["price_high", "price_low"]].astype(float).mean(axis=1),
                qty=dd["quantity"].astype(float),
            )
            lo, hi = float(pts["price"].min()), float(pts["price"].max())
            pad = max(0.002, (hi - lo) * 0.15)
            xs = alt.Scale(
                domain=[lo - pad, max(hi, float(a["fund_implied_price_local"])) + pad],
                nice=False,
                zero=False,
            )
            dots = (
                alt.Chart(pts)
                .mark_circle(color=SERIES_1, size=70, opacity=1, stroke="#ffffff", strokeWidth=2)
                .encode(
                    x=alt.X(
                        "price:Q",
                        title=f"Price ({a['currency']})",
                        scale=xs,
                        axis=alt.Axis(format=".3f", tickCount=8),
                    ),
                    y=alt.Y(
                        "discloser:N",
                        title=None,
                        sort=alt.EncodingSortField("qty", op="sum", order="descending"),
                        axis=alt.Axis(labelLimit=260),
                    ),
                    tooltip=[
                        alt.Tooltip("discloser:N", title="Discloser"),
                        alt.Tooltip("form_type:N", title="Form"),
                        alt.Tooltip("side:N", title="Side"),
                        alt.Tooltip("qty:Q", title="Quantity", format=",.0f"),
                        alt.Tooltip("price:Q", title="Price", format=".4f"),
                    ],
                )
            )
            refs = pd.DataFrame(
                {
                    "x": [float(a["fund_implied_price_local"]), float(a["secondary_close_local"])],
                    "label": ["fund-implied", f"{a['secondary_source']} close"],
                }
            ).dropna()
            rules = (
                alt.Chart(refs)
                .mark_rule(color=INK_SECONDARY, strokeDash=[4, 3], strokeWidth=1.5)
                .encode(
                    x=alt.X("x:Q", scale=xs),
                    tooltip=[
                        alt.Tooltip("label:N", title="Reference"),
                        alt.Tooltip("x:Q", title="Price", format=".4f"),
                    ],
                )
            )
            same = len(refs) == 2 and abs(refs["x"].iloc[0] - refs["x"].iloc[1]) < 1e-4
            refs_lbl = refs.head(1).assign(
                label=f"fund-implied = {a['secondary_source']} close"
                if same
                else refs["label"].iloc[0]
            )
            rule_labels = (
                alt.Chart(refs_lbl)
                .mark_text(align="right", dx=-6, dy=-6, color=INK_SECONDARY, fontSize=11)
                .encode(x=alt.X("x:Q", scale=xs), y=alt.value(0), text="label:N")
            )
            n_disc = pts["discloser"].nunique()
            st.altair_chart(
                styled((rules + dots + rule_labels).properties(height=max(260, 22 * n_disc))),
                width="stretch",
            )
            st.caption("Table view")
            st.dataframe(
                dd[
                    [
                        "announcement_id",
                        "form_type",
                        "discloser",
                        "dealing_date",
                        "side",
                        "quantity",
                        "price_high",
                        "price_low",
                        "price_unit",
                    ]
                ],
                hide_index=True,
                width="stretch",
            )

        st.subheader("Secondary vendor reliability — same vendor, other LSE holdings")
        rel = frames["secondary_reliability"]
        st.dataframe(
            with_badges(
                rel[
                    [
                        "yahoo_ticker",
                        "pdf_description",
                        "primary_close_local",
                        "secondary_close_local",
                        "diff_bp",
                        "status",
                    ]
                ],
                ["status"],
            ),
            hide_index=True,
            width="stretch",
            column_config={"diff_bp": st.column_config.NumberColumn(format="%.4f")},
        )

        ev = frames["corporate_events"]
        tl = ev[ev["isin"] == a["isin"]]
        if not tl.empty:
            st.subheader("Acquisition and delisting timeline")
            st.dataframe(
                tl[["event_date", "event_type", "description", "source", "url"]],
                hide_index=True,
                width="stretch",
                column_config={"url": st.column_config.LinkColumn("RNS")},
            )
        with st.expander("Closing the exception: licensed-terminal retrieval (Bloomberg / LSEG)"):
            doc = ROOT / "docs" / "beazley_price_investigation.md"
            st.markdown(
                doc.read_text(encoding="utf-8")
                if doc.exists()
                else "See docs/beazley_price_investigation.md"
            )

# --- FX ---------------------------------------------------------------------------
with tab_fx:
    fx = frames["fx"].copy()
    st.subheader("ECB reference rate vs fund closing rate (note 2 k)")
    st.caption(
        "Positive = ECB quotes more foreign currency per EUR (lower EUR value). Differences reflect fixing time: ECB 14:15 CET vs the fund's closing rates."
    )
    lim = max(tol["fx_exception_rel"] * 1e4 * 1.2, float(fx["diff_bp"].abs().max()) * 1.1)
    bands = pd.DataFrame(
        [
            {
                "x0": -tol["fx_exception_rel"] * 1e4,
                "x1": tol["fx_exception_rel"] * 1e4,
                "fill": BAND_TOLERANCE,
            },
            {"x0": -tol["fx_agree_rel"] * 1e4, "x1": tol["fx_agree_rel"] * 1e4, "fill": BAND_AGREE},
        ]
    )
    band = (
        alt.Chart(bands)
        .mark_rect()
        .encode(
            x=alt.X("x0:Q", scale=alt.Scale(domain=[-lim, lim], nice=False)),
            x2="x1:Q",
            color=alt.Color("fill:N", scale=None, legend=None),
        )
    )
    bars = (
        alt.Chart(fx)
        .mark_bar(color=SERIES_1, height=16, cornerRadius=4)
        .encode(
            x=alt.X(
                "diff_bp:Q",
                title="ECB vs fund rate (bp)",
                scale=alt.Scale(domain=[-lim, lim], nice=False),
                axis=alt.Axis(values=list(range(-50, 51, 10))),
            ),
            x2=alt.datum(0),
            y=alt.Y(
                "currency:N",
                sort=alt.EncodingSortField("exposure_eur", order="descending"),
                title=None,
            ),
            tooltip=[
                alt.Tooltip("currency:N"),
                alt.Tooltip("fund_rate:Q", format=".7f"),
                alt.Tooltip("ecb_rate:Q", format=".4f"),
                alt.Tooltip("diff_bp:Q", title="Diff (bp)", format="+.2f"),
                alt.Tooltip("exposure_eur:Q", title="Exposure (EUR)", format=",.2f"),
                alt.Tooltip("fx_effect_eur:Q", title="FX effect (EUR)", format=",.2f"),
                alt.Tooltip("status:N"),
            ],
        )
    )
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=AXIS).encode(x="x:Q")
    st.altair_chart(styled((band + zero + bars).properties(height=320)), width="stretch")
    st.caption("Table view")
    st.dataframe(
        with_badges(fx, ["status"]),
        hide_index=True,
        width="stretch",
        column_config={
            "fund_rate": st.column_config.NumberColumn(format="%.7f"),
            "ecb_rate": st.column_config.NumberColumn(format="%.5f"),
        },
    )

# --- NAV -------------------------------------------------------------------------
with tab_nav:
    nav = frames["nav"].iloc[0]
    c1, c2, c3 = st.columns(3)
    c1.metric(
        "NAV difference",
        eur(nav["nav_diff_eur"]),
        badge(nav["materiality_assessment"]),
        delta_color="off",
        delta_arrow="off",
    )
    c2.metric(
        "vs tolerance threshold",
        f"{nav['nav_rel_diff']:+.4%}",
        badge(nav["nav_error_threshold_status"]),
        delta_color="off",
        delta_arrow="off",
    )
    c3.metric(
        "Unverified securities",
        eur(nav["unverified_securities_eur"]),
        f"{nav['unverified_pct_nav']:.2%} of NAV",
        delta_color="off",
        delta_arrow="off",
    )
    st.subheader("NAV evidence bridge")
    st.caption(
        "Step 4 is the baseline independent NAV (primary evidence only); steps 5–7 add the secondary evidence and do not replace it; step 9 bounds the possible error."
    )
    nb = frames["nav_bridge"].copy()
    for c in ("amount_eur", "nav_eur", "range_low_eur", "range_high_eur"):
        nb[c] = nb[c].map(lambda x: "" if pd.isna(x) else f"{x:,.2f}")
    st.dataframe(
        with_badges(nb, ["assessment"]).fillna(""),
        hide_index=True,
        width="stretch",
        column_order=[
            "step",
            "line_item",
            "nav_eur",
            "amount_eur",
            "range_low_eur",
            "range_high_eur",
            "assessment",
            "evidence",
        ],
        column_config={
            "line_item": st.column_config.TextColumn("line item", width="large"),
            "nav_eur": st.column_config.TextColumn("NAV (EUR)", width=130),
            "amount_eur": st.column_config.TextColumn("amount (EUR)", width=110),
            "range_low_eur": st.column_config.TextColumn("range low (EUR)", width=110),
            "range_high_eur": st.column_config.TextColumn("range high (EUR)", width=110),
        },
    )
    st.subheader("NAV per share by class")
    st.dataframe(
        with_badges(
            frames["nav_per_share"], ["recalculation_status", "nav_error_threshold_status"]
        ),
        hide_index=True,
        width="stretch",
    )
    st.subheader("Full NAV recalculation")
    st.dataframe(frames["nav"].T.rename(columns={0: "value"}).astype(str), width="stretch")

# --- Mapping -----------------------------------------------------------------------
with tab_map:
    st.subheader("Identifier & ticker mapping verification")
    st.caption(
        "The report lists no ISINs. Each mapping is evidenced by ISIN check digit, quote currency, issuer-name similarity (Jaro–Winkler) and price agreement."
    )
    m = frames["mapping"]
    manual = m[m["verification_status"] != "VERIFIED"]
    for _, r in manual.iterrows():
        with st.expander(
            f"{badge(r['verification_status'])} — {r['description']} ({r['yahoo_ticker']})",
            expanded=True,
        ):
            st.write(r["manual_review_note"])
    st.dataframe(
        with_badges(
            m[
                [
                    "holding_id",
                    "currency",
                    "description",
                    "isin",
                    "isin_checksum_valid",
                    "yahoo_ticker",
                    "exchange_mic",
                    "quote_currency_source",
                    "quote_currency_consistent",
                    "source_long_name",
                    "name_similarity",
                    "price_status",
                    "verification_status",
                ]
            ],
            ["price_status", "verification_status"],
        ),
        hide_index=True,
        width="stretch",
        column_config={
            "name_similarity": st.column_config.ProgressColumn(
                min_value=0.0, max_value=1.0, format="%.3f"
            )
        },
    )

# --- Classification ------------------------------------------------------------------
with tab_class:
    st.subheader("Industrial & geographical classification — recalculated vs report p.25")
    st.dataframe(
        with_badges(frames["classification"], ["status"]),
        hide_index=True,
        width="stretch",
        column_config={
            "recalculated_pct": st.column_config.NumberColumn(format="%.4f"),
            "diff_pct_points": st.column_config.NumberColumn(format="%.4f"),
        },
    )
    st.subheader("'% of total net assets' column recalculation")
    st.dataframe(frames["pct_nav"], hide_index=True, width="stretch")

# --- Exceptions -----------------------------------------------------------------------
with tab_exc:
    exc = frames["exceptions"]
    st.subheader(f"Exceptions & open items ({len(exc)})")
    if exc.empty:
        st.success("No exceptions.")
    else:
        st.dataframe(with_badges(exc, ["severity"]), hide_index=True, width="stretch")
        for _, a in frames["alt_evidence"].iterrows():
            st.info(
                f"**{a['description']}** — no primary close. Secondary evidence: {a['secondary_source']} close "
                f"{a['secondary_close_local']:.4f} {a['currency']} vs fund-implied {a['fund_implied_price_local']:.4f} → {badge(a['secondary_evidence_conclusion'])}; "
                f"dealing range {a['dealing_range_low']:.4f}–{a['dealing_range_high']:.4f} bounds the error to EUR {a['misstatement_at_range_low_eur']:,.2f} … {a['misstatement_at_range_high_eur']:,.2f}. "
                "Kept open until the LSE official close is filed from Bloomberg or LSEG (see the Price evidence tab)."
            )

# --- Independent validation -----------------------------------------------------------
with tab_valid:
    st.subheader("Independent re-performance (pure Python, no DuckDB)")
    st.caption(
        "A second implementation — Decimal arithmetic, its own price and ECB selection, a second PDF extraction from word geometry — "
        "re-performs each procedure and compares its answer with the SQL warehouse. Run alone with `fundaudit validate`."
    )
    if validation.empty:
        st.warning("No validation output yet. Run `fundaudit validate`.")
    else:
        counts = validation["status"].value_counts()
        v = st.columns(3)
        v[0].metric("Checks", len(validation))
        v[1].metric("Pass", int(counts.get("PASS", 0)))
        v[2].metric("Warn / Fail", f"{int(counts.get('WARN', 0))} / {int(counts.get('FAIL', 0))}")
        areas = ["All"] + list(dict.fromkeys(validation["area"]))
        pick = st.selectbox("Area", areas)
        vv = validation if pick == "All" else validation[validation["area"] == pick]
        for _, r in vv[vv["status"] != "PASS"].iterrows():
            st.warning(
                f"**{r['check_id']} {r['status']}** — {r['objective']}  \n{r['actual']}  \n{r['detail'] if isinstance(r['detail'], str) else ''}"
            )
        st.dataframe(with_badges(vv, ["status"]), hide_index=True, width="stretch")

# --- Lineage --------------------------------------------------------------------------
with tab_lineage:
    st.subheader("Data lineage — every holding traced to the PDF")
    st.dataframe(
        frames["holdings"][
            [
                "holding_id",
                "currency",
                "quantity",
                "description",
                "cost_eur",
                "market_value_eur",
                "pct_net_assets",
                "page",
                "line_no",
                "raw_line",
            ]
        ],
        hide_index=True,
        width="stretch",
    )
    st.subheader("Located statement pages")
    st.dataframe(frames["page_map"], hide_index=True, width="stretch")
    st.subheader("Accounting policies (note 2)")
    for _, p in frames["policies"].iterrows():
        with st.expander(
            f"{p['note']} {p['title']} (p.{p['page']})", expanded=p["note"] in ("2 b)", "2 k)")
        ):
            st.write(p["text"])

# --- Methodology ----------------------------------------------------------------------
with tab_method:
    from fundaudit.reporting.workpaper import PROCEDURES

    st.subheader("Procedures performed")
    st.dataframe(
        pd.DataFrame(
            PROCEDURES, columns=["ref", "procedure", "description", "assertion", "implementation"]
        ),
        hide_index=True,
        width="stretch",
    )
    st.markdown(
        "- **Independent price:** Yahoo Finance unadjusted *Close*, last available on or before the valuation date; "
        "splits after the valuation date reversed; LSE pence (GBp) × 0.01.\n"
        "- **Independent FX:** ECB euro reference rates (14:15 CET), last fixing on or before the valuation date.\n"
        "- **Decomposition:** valuation difference = price effect (at fund FX) + FX effect (ECB vs fund rate) — an exact identity.\n"
        "- **Materiality:** overall 0.5% of NAV; performance 75%; clearly trivial 5%. NAV error threshold per CSSF Circular 24/856 (UCITS range 0.5%–1%; 0.5% used).\n"
        "- **Evidence hierarchy:** primary = Yahoo close; secondary = a vendor that agrees with the primary source on every other LSE holding, "
        "plus prices dealt on the valuation date from Takeover Code Form 8 disclosures; the fund's own price is never evidence.\n"
        "- **Independent re-performance:** `fundaudit.validation` re-computes each procedure without DuckDB.\n"
        "- **Scope limits:** cash and other net assets agreed to the report only (no bank/broker confirmations)."
    )
