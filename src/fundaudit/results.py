"""Read audit results back from the warehouse views into Python objects."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from fundaudit.warehouse import connect

VIEWS = {
    "materiality": "v_materiality",
    "controls": "v_control_reconciliation",
    "casting": "v_casting_checks",
    "fx": "v_fx_comparison",
    "valuation": "v_independent_valuation",
    "valuation_summary": "v_valuation_summary",
    "nav": "v_nav_independent",
    "nav_per_share": "v_nav_per_share",
    "mapping": "v_mapping_verification",
    "classification": "v_classification_recon",
    "pct_nav": "v_pct_nav_recalc",
    "exceptions": "v_exceptions",
    "secondary_reliability": "v_secondary_reliability",
    "secondary_reliability_summary": "v_secondary_reliability_summary",
    "dealing_summary": "v_dealing_summary",
    "alt_evidence": "v_alt_price_evidence",
    "price_evidence": "v_price_evidence",
    "price_evidence_summary": "v_price_evidence_summary",
    "nav_bridge": "v_nav_evidence_bridge",
}
SOURCE_TABLES = {
    "holdings": "pdf_holdings",
    "net_assets": "pdf_net_assets",
    "operations": "pdf_operations",
    "share_classes": "pdf_share_classes",
    "fund_fx": "pdf_fx_rates",
    "policies": "pdf_policies",
    "page_map": "pdf_page_map",
    "sources": "doc_sources",
    "unparsed": "pdf_unparsed_lines",
    "dealing_disclosures": "mkt_dealing_disclosures",
    "dealing_disclosures_index": "mkt_dealing_disclosures_index",
    "secondary_prices": "mkt_secondary_prices",
    "corporate_events": "ref_corporate_events",
}


@dataclass
class AuditResults:
    frames: dict[str, pd.DataFrame]

    def __getitem__(self, key: str) -> pd.DataFrame:
        return self.frames[key]

    def headline(self) -> dict[str, Any]:
        f = self.frames
        nav = f["nav"].iloc[0].to_dict()
        mat = f["materiality"].iloc[0].to_dict()
        val = f["valuation"]
        status_counts = val["price_status"].value_counts().to_dict()
        reported_mv = float(val["reported_mv_eur"].astype(float).sum())
        verified_mv = float(
            val.loc[val["independent_mv_eur"].notna(), "reported_mv_eur"].astype(float).sum()
        )
        exc = f["exceptions"]
        tiers = (
            f["price_evidence"].groupby("evidence_tier")["reported_mv_eur"].agg(["count", "sum"])
            if "price_evidence" in f
            else None
        )
        rel = (
            f["secondary_reliability_summary"].iloc[0].to_dict()
            if "secondary_reliability_summary" in f
            else {}
        )
        bridge = f["nav_bridge"].set_index("step") if "nav_bridge" in f else None

        def tier(name: str, col: str):
            return float(tiers.loc[name, col]) if tiers is not None and name in tiers.index else 0.0

        return {
            "controls_passed": int((f["controls"]["status"] == "PASS").sum()),
            "controls_total": int(len(f["controls"])),
            "casting_passed": int((f["casting"]["status"] == "PASS").sum()),
            "casting_total": int(len(f["casting"])),
            "holdings": int(len(val)),
            "price_status_counts": {k: int(v) for k, v in status_counts.items()},
            "coverage_by_value": verified_mv / reported_mv if reported_mv else 0.0,
            "fx_status_counts": {k: int(v) for k, v in f["fx"]["status"].value_counts().items()},
            "mapping_status_counts": {
                k: int(v) for k, v in f["mapping"]["verification_status"].value_counts().items()
            },
            "classification_passed": int((f["classification"]["status"] == "PASS").sum()),
            "classification_total": int(len(f["classification"])),
            "navps_recalc_passed": int(
                (f["nav_per_share"]["recalculation_status"] == "PASS").sum()
            ),
            "share_classes": int(len(f["nav_per_share"])),
            "exceptions_by_severity": {k: int(v) for k, v in exc["severity"].value_counts().items()}
            if not exc.empty
            else {},
            "exceptions_total": int(len(exc)),
            "reported_nav_eur": float(nav["reported_nav_eur"]),
            "independent_nav_eur": float(nav["independent_nav_eur"]),
            "nav_diff_eur": float(nav["nav_diff_eur"]),
            "nav_rel_diff": float(nav["nav_rel_diff"]),
            "price_effect_eur": float(nav["price_effect_eur"]),
            "fx_effect_eur": float(nav["fx_effect_eur"]),
            "unverified_securities_eur": float(nav["unverified_securities_eur"]),
            "unverified_holdings": int(nav["unverified_holdings"]),
            "materiality_assessment": nav["materiality_assessment"],
            "pricing_difference_assessment": nav["pricing_difference_assessment"],
            "unverified_exposure_assessment": nav["unverified_exposure_assessment"],
            "nav_error_threshold_status": nav["nav_error_threshold_status"],
            "overall_materiality_eur": float(mat["overall_materiality_eur"]),
            "performance_materiality_eur": float(mat["performance_materiality_eur"]),
            "clearly_trivial_eur": float(mat["clearly_trivial_eur"]),
            # evidence hierarchy (v2): headline coverage counts PRIMARY evidence only
            "evidence_tier_holdings": {
                t: int(tier(t, "count")) for t in ("PRIMARY", "SECONDARY", "NONE")
            },
            "coverage_primary_by_value": tier("PRIMARY", "sum") / reported_mv
            if reported_mv
            else 0.0,
            "coverage_secondary_by_value": tier("SECONDARY", "sum") / reported_mv
            if reported_mv
            else 0.0,
            "secondary_vendor_reliability": rel.get("reliability_conclusion"),
            "secondary_vendor_compared": int(rel.get("compared") or 0),
            "secondary_vendor_agreed": int(rel.get("agreed") or 0),
            "independent_nav_incl_secondary_eur": float(bridge.loc[7, "nav_eur"])
            if bridge is not None
            else None,
            "secondary_misstatement_range_eur": [
                None
                if bridge is None
                or bridge.loc[9, "range_low_eur"] != bridge.loc[9, "range_low_eur"]
                else float(bridge.loc[9, "range_low_eur"]),
                None
                if bridge is None
                or bridge.loc[9, "range_high_eur"] != bridge.loc[9, "range_high_eur"]
                else float(bridge.loc[9, "range_high_eur"]),
            ],
        }


def load_results(db_path: Path) -> AuditResults:
    con = connect(db_path, read_only=True)
    try:
        frames = {
            key: con.execute(f"SELECT * FROM {view}").fetchdf() for key, view in VIEWS.items()
        }
        frames.update(
            {
                key: con.execute(f"SELECT * FROM {table}").fetchdf()
                for key, table in SOURCE_TABLES.items()
            }
        )
    finally:
        con.close()
    return AuditResults(frames)
