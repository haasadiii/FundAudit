"""Integration tests on the real annual report and cached market data.

These assert the *engagement results*: they will fail if the source document,
the security master or the cached market data change in a way that alters a
conclusion — which is exactly when a reviewer should look again.
"""

import json
from decimal import Decimal

import openpyxl
import pytest

pytestmark = pytest.mark.integration


# --- extraction ---------------------------------------------------------------
def test_sections_found_on_expected_printed_pages(extraction):
    pm = extraction.page_map
    pages = pm[pm["section"] != "notes"].groupby("section")["printed_page"].apply(tuple).to_dict()
    assert pages == {
        "net_assets": (20,),
        "operations": (21,),
        "statistics": (22,),
        "investments": (23, 24),
        "classification": (25,),
    }
    assert extraction.warnings == []


def test_extraction_complete_no_unparsed_lines(extraction):
    assert extraction.unparsed.empty, extraction.unparsed


def test_all_holdings_extracted(extraction):
    h = extraction.holdings
    assert len(h) == 71
    assert h.groupby("currency").size().to_dict() == {
        "CHF": 6,
        "DKK": 1,
        "EUR": 47,
        "GBP": 15,
        "SEK": 1,
        "USD": 1,
    }
    assert h["holding_id"].is_unique


def test_extracted_totals_equal_control_totals_exactly(extraction, cfg):
    ct = cfg.control_totals
    assert extraction.holdings["market_value_eur"].sum() == Decimal(
        f"{ct['securities_market_value']:.2f}"
    )
    assert extraction.holdings["cost_eur"].sum() == Decimal(
        f"{ct['securities_acquisition_cost']:.2f}"
    )


def test_fund_fx_rates_and_policies(extraction):
    fx = extraction.fx_rates
    eur = fx[fx["base_currency"] == "EUR"].set_index("quote_currency")["rate"]
    assert eur["GBP"] == Decimal("0.8613518") and eur["USD"] == Decimal("1.1431000")
    assert len(eur) == 10
    policy = extraction.policies.set_index("note").loc["2 b)", "text"]
    assert "last available closing price" in policy


# --- pipeline results ------------------------------------------------------------
def test_control_totals_all_pass(offline_run):
    controls = offline_run.results["controls"]
    assert (controls["status"] == "PASS").all(), controls
    assert len(controls) == 5


def test_casting_all_pass(offline_run):
    casting = offline_run.results["casting"]
    assert (casting["status"] == "PASS").all(), casting[casting["status"] != "PASS"]


def test_price_testing_results(offline_run):
    val = offline_run.results["valuation"].set_index("description")
    counts = val["price_status"].value_counts().to_dict()
    assert counts == {"AGREED": 70, "NOT_VERIFIED": 1}
    assert val.loc["Beazley Plc", "price_status"] == "NOT_VERIFIED"
    assert val.loc["Beazley Plc", "alternative_procedure_result"] == "CORROBORATED"
    # the Roche participation certificate (ROP) prices to the fund's value
    assert val.loc["Roche Holding Ltd Partizsch", "price_status"] == "AGREED"
    assert not val["stale_price_flag"].any()


def test_decomposition_identity_real_data(offline_run):
    v = offline_run.results["valuation"].dropna(subset=["independent_mv_eur"])
    assert (
        (v["price_effect_eur"] + v["fx_effect_eur"] - v["valuation_diff_eur"]).abs() < 1e-6
    ).all()


def test_nav_conclusions(offline_run):
    h = offline_run.headline
    assert h["nav_error_threshold_status"] == "WITHIN_THRESHOLD"
    assert abs(h["price_effect_eur"]) < h["clearly_trivial_eur"]
    assert h["materiality_assessment"] in {"CLEARLY_TRIVIAL", "BELOW_PERFORMANCE_MATERIALITY"}
    assert h["navps_recalc_passed"] == h["share_classes"] == 2
    assert h["nav_diff_eur"] == pytest.approx(h["price_effect_eur"] + h["fx_effect_eur"], abs=0.01)


def test_mapping_and_classification(offline_run):
    mapping = offline_run.results["mapping"].set_index("description")
    assert mapping.loc["Roche Holding Ltd Partizsch", "verification_status"] == "VERIFIED_MANUAL"
    assert set(mapping["verification_status"]) <= {"VERIFIED", "VERIFIED_MANUAL", "NO_SOURCE_PRICE"}
    assert (mapping["quote_currency_consistent"].fillna(True)).all()
    cls = offline_run.results["classification"]
    assert (cls["status"] == "PASS").all(), cls[cls["status"] != "PASS"]


def test_exceptions_log(offline_run):
    exc = offline_run.results["exceptions"]
    assert len(exc) == 1
    row = exc.iloc[0]
    # v2: secondary evidence lowers Beazley from MEDIUM to LOW, but the item stays OPEN
    assert row["ref"] == "H057" and row["severity"] == "LOW"
    assert row["status"].startswith("NOT_VERIFIED (primary source)")
    assert "AGREED_SECONDARY_SOURCE" in row["status"] and "CORROBORATED" in row["status"]
    assert row["action"].startswith("OPEN")


# --- v1 baseline (independent technical review) is preserved -------------------------
def test_v1_baseline_preserved(offline_run, cfg):
    h = offline_run.headline
    assert round(h["reported_nav_eur"], 2) == 334_577_833.77
    assert round(h["independent_nav_eur"], 2) == 334_529_264.96
    assert round(h["nav_diff_eur"], 2) == -48_568.81
    assert round(h["nav_rel_diff"], 6) == -0.000145
    assert h["holdings"] == 71 and h["price_status_counts"].get("AGREED") == 70
    assert round(h["coverage_by_value"], 4) == 0.9895
    import pandas as pd

    assert len(pd.read_csv(cfg.raw_market_dir / "yahoo_prices.csv")) == 699


# --- v2: price evidence hierarchy for Beazley -----------------------------------------
def test_coverage_counts_primary_evidence_only(offline_run):
    h = offline_run.headline
    assert h["evidence_tier_holdings"] == {"PRIMARY": 70, "SECONDARY": 1, "NONE": 0}
    assert h["coverage_primary_by_value"] == pytest.approx(
        h["coverage_by_value"]
    )  # not forced to 100%
    assert h["coverage_primary_by_value"] + h["coverage_secondary_by_value"] == pytest.approx(1.0)


def test_beazley_secondary_evidence(offline_run):
    a = offline_run.results["alt_evidence"].set_index("description").loc["Beazley Plc"]
    assert a["isin"] == "GB00BYQ0JC66" and a["primary_price_status"] == "NOT_VERIFIED"
    assert a["fund_implied_price_local"] == pytest.approx(12.87, abs=1e-6)
    assert (
        a["secondary_close_quoted"] == pytest.approx(1287.00) and a["secondary_quote_unit"] == "GBp"
    )
    assert a["secondary_close_local"] == pytest.approx(12.87)
    assert not bool(a["secondary_carry_forward_flag"])
    assert (
        a["reliability_conclusion"] == "RELIABLE"
        and a["reliability_compared"] == a["reliability_agreed"] == 13
    )
    assert (a["disclosures"], a["disclosers"], a["dealing_rows"]) == (16, 15, 148)
    assert (a["dealing_range_low"], a["dealing_range_high"]) == pytest.approx((12.8536, 12.8725))
    assert bool(a["implied_within_dealing_range"])
    assert round(a["misstatement_at_range_low_eur"], 2) == -4297.88
    assert round(a["misstatement_at_range_high_eur"], 2) == 655.25
    assert a["secondary_evidence_conclusion"] == "AGREED_SECONDARY_SOURCE"


def test_nav_evidence_bridge(offline_run):
    b = offline_run.results["nav_bridge"].set_index("step")
    h = offline_run.headline
    assert b.loc[4, "nav_eur"] == pytest.approx(h["independent_nav_eur"])  # baseline unchanged
    assert round(b.loc[7, "nav_eur"], 2) == 334_527_589.14
    assert (
        max(abs(b.loc[9, "range_low_eur"]), abs(b.loc[9, "range_high_eur"]))
        < h["clearly_trivial_eur"]
    )


def test_corporate_events_register(offline_run):
    ev = offline_run.results["corporate_events"]
    bez = ev[ev["isin"] == "GB00BYQ0JC66"].set_index("event_type")["event_date"].astype(str)
    assert bez["OFFER_ANNOUNCED"] == "2026-03-02"
    assert bez["LAST_DAY_OF_DEALINGS"] == "2026-09-30"
    assert bez["CANCELLATION"] == "2026-10-02"
    # the shares were still listed on the valuation date
    assert bez["OFFER_ANNOUNCED"] < "2026-06-30" < bez["LAST_DAY_OF_DEALINGS"]


def test_deliverables_written(offline_run):
    out = offline_run.outputs
    for key in (
        "workpaper",
        "memo",
        "exceptions",
        "valuation",
        "manifest",
        "alt_evidence",
        "nav_bridge",
        "validation_csv",
        "validation_md",
    ):
        assert out[key].exists() and out[key].stat().st_size > 0
    wb = openpyxl.load_workbook(out["workpaper"], read_only=True)
    assert len(wb.sheetnames) == 21
    assert {
        "Lead",
        "1_Control_Totals",
        "3_Valuation",
        "3b_Price_Evidence",
        "3c_Dealing_Disclosures",
        "3d_Vendor_Reliability",
        "5_FX",
        "6_NAV",
        "6c_NAV_Bridge",
        "10_Exceptions",
        "11_Lineage",
        "14_Independent_Validation",
        "15_Corporate_Events",
    } <= set(wb.sheetnames)
    memo = out["memo"].read_text(encoding="utf-8")
    assert "334,577,833.77" in memo and "Beazley" in memo
    assert (
        "AGREED_SECONDARY_SOURCE" in memo
        and "NAV evidence bridge" in memo
        and "Independent re-performance" in memo
    )
    manifest = json.loads(out["manifest"].read_text(encoding="utf-8"))
    assert manifest["independent_validation"] == offline_run.validation_summary
