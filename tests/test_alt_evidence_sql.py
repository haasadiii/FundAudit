"""Secondary price evidence (SQL 35) on the synthetic fund.

Gamma AG has no primary-source close. These tests pin down when secondary
evidence may be relied on, and, as important, when it must NOT be:
unreliable vendor, carried-forward price, disagreement with the fund price.
The fund-implied price is never evidence of itself.
"""

from __future__ import annotations

import dataclasses

import pytest
from conftest import synthetic_alt_evidence, synthetic_tables

pytest.importorskip("duckdb")

GAMMA_IMPLIED = 190.00  # 2,000.00 EUR x 0.95 / 10 shares


def build(tmp_path, cfg, min_sample: int | None = 2, **alt_kwargs):
    import duckdb

    from fundaudit.warehouse import build_warehouse

    if min_sample is not None:
        cfg = dataclasses.replace(
            cfg, tolerances={**cfg.tolerances, "secondary_reliability_min_sample": min_sample}
        )
    tables = synthetic_tables()
    if alt_kwargs.get("variant", "gamma"):
        tables.update(synthetic_alt_evidence(**{"variant": "gamma", **alt_kwargs}))
    db = build_warehouse(cfg, tables, tmp_path / "alt.duckdb")
    return duckdb.connect(str(db), read_only=True)


def alt_row(con):
    df = con.execute("SELECT * FROM v_alt_price_evidence").fetchdf()
    assert len(df) == 1
    return df.iloc[0]


def tiers(con):
    return (
        con.execute("SELECT description, evidence_tier FROM v_price_evidence")
        .fetchdf()
        .set_index("description")["evidence_tier"]
        .to_dict()
    )


# --- reliability of the secondary vendor ---------------------------------------
def test_reliability_uses_primary_close_after_split_and_pence(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg)
    rel = con.execute("SELECT * FROM v_secondary_reliability").fetchdf().set_index("yahoo_ticker")
    # ALPHA: Yahoo shows 5.00 (split-adjusted); as-traded close 10.00 must agree with the vendor's 10.00
    assert rel.loc["ALPHA.PA", "primary_close_local"] == pytest.approx(10.00)
    assert rel.loc["ALPHA.PA", "secondary_close_local"] == pytest.approx(10.00)
    # BETA: 500 GBp from both sources -> 5.00 GBP
    assert rel.loc["BETA.L", "secondary_close_local"] == pytest.approx(5.00)
    assert set(rel["status"]) == {"AGREED"}
    summ = con.execute("SELECT * FROM v_secondary_reliability_summary").fetchdf().iloc[0]
    assert summ["compared"] == 2 and summ["reliability_conclusion"] == "RELIABLE"


def test_small_sample_is_not_reliable(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg, min_sample=5)  # engagement setting: at least 5 comparisons
    a = alt_row(con)
    assert a["reliability_conclusion"] == "NOT_DEMONSTRATED"
    assert a["secondary_evidence_conclusion"] == "SECONDARY_SOURCE_NOT_RELIABILITY_TESTED"
    assert tiers(con)["Gamma AG"] == "NONE"


def test_vendor_disagreeing_on_sample_is_not_reliable(tmp_path, synthetic_cfg):
    import duckdb

    from fundaudit.warehouse import build_warehouse

    cfg = dataclasses.replace(
        synthetic_cfg,
        tolerances={**synthetic_cfg.tolerances, "secondary_reliability_min_sample": 2},
    )
    tables = synthetic_tables()
    alt = synthetic_alt_evidence("gamma")
    prices = alt["mkt_secondary_prices"]
    prices.loc[prices["yahoo_ticker"] == "BETA.L", "close"] = 510.0  # +200 bp vs primary
    tables.update(alt)
    con = duckdb.connect(str(build_warehouse(cfg, tables, tmp_path / "bad.duckdb")), read_only=True)
    rel = (
        con.execute("SELECT yahoo_ticker, status FROM v_secondary_reliability")
        .fetchdf()
        .set_index("yahoo_ticker")["status"]
    )
    assert rel["BETA.L"] == "EXCEPTION"
    assert (
        alt_row(con)["secondary_evidence_conclusion"] == "SECONDARY_SOURCE_NOT_RELIABILITY_TESTED"
    )
    exc = con.execute("SELECT area, ref FROM v_exceptions WHERE area = 'Price evidence'").fetchdf()
    assert exc["ref"].tolist() == ["BETA.L"]


# --- assessment of the target holding --------------------------------------------
def test_agreed_secondary_source_and_dealing_bound(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg)
    a = alt_row(con)
    assert a["primary_price_status"] == "NOT_VERIFIED"
    assert a["fund_implied_price_local"] == pytest.approx(GAMMA_IMPLIED)
    assert a["secondary_close_local"] == pytest.approx(190.00)
    assert a["secondary_price_date"].isoformat()[:10] == "2026-06-30"  # not the 29-Jun row
    # dealing range ignores the line whose unit could not be determined (150.00 'UNKNOWN')
    assert (a["dealing_range_low"], a["dealing_range_high"]) == pytest.approx((189.80, 190.10))
    assert a["disclosures"] == 2 and a["dealing_rows"] == 3
    assert a["dealing_vwap"] == pytest.approx((4 * 189.80 + 6 * 190.10 + 10 * 190.00) / 20)
    assert bool(a["implied_within_dealing_range"])
    assert a["misstatement_at_range_low_eur"] == pytest.approx(10 * (189.80 - 190.00) / 0.95)
    assert a["misstatement_at_range_high_eur"] == pytest.approx(10 * (190.10 - 190.00) / 0.95)
    assert a["max_potential_misstatement_eur"] == pytest.approx(10 * 0.20 / 0.95)
    assert a["secondary_evidence_conclusion"] == "AGREED_SECONDARY_SOURCE"
    assert tiers(con) == {"Gamma AG": "SECONDARY", "Alpha SA": "PRIMARY", "Beta Plc": "PRIMARY"}


def test_secondary_evidence_lowers_severity_but_stays_open(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg)
    exc = con.execute("SELECT * FROM v_exceptions WHERE ref = 'H001'").fetchdf().iloc[0]
    assert exc["severity"] == "LOW"  # bound 2.11 <= clearly trivial 2.475
    assert exc["status"].startswith("NOT_VERIFIED (primary source)")
    assert "AGREED_SECONDARY_SOURCE" in exc["status"]
    assert exc["action"].startswith("OPEN")
    assert exc["amount_eur"] == pytest.approx(10 * 0.20 / 0.95)


def test_without_secondary_evidence_the_exception_is_high(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg, variant=None)
    assert con.execute("SELECT count(*) FROM v_alt_price_evidence").fetchone()[0] == 0
    exc = con.execute("SELECT severity FROM v_exceptions WHERE ref = 'H001'").fetchone()[0]
    assert exc == "HIGH"  # 2,000 > performance materiality, no offer evidence
    assert tiers(con)["Gamma AG"] == "NONE"


def test_carried_forward_secondary_price_is_not_evidence(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg, carry_forward=True)
    assert alt_row(con)["secondary_evidence_conclusion"] == "SECONDARY_PRICE_CARRIED_FORWARD"
    assert tiers(con)["Gamma AG"] == "NONE"


def test_secondary_price_disagreeing_with_fund_is_an_exception(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg, gamma_close=200.00)  # +526 bp
    a = alt_row(con)
    assert a["secondary_evidence_conclusion"] == "EXCEPTION_SECONDARY_SOURCE"
    assert tiers(con)["Gamma AG"] == "NONE"


# --- coverage and NAV bridge ---------------------------------------------------------
def test_headline_coverage_counts_primary_evidence_only(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg)
    summ = (
        con.execute("SELECT * FROM v_price_evidence_summary").fetchdf().set_index("evidence_tier")
    )
    total = 1000.00 + 5882.35 + 2000.00
    assert summ.loc["PRIMARY", "share_of_securities"] == pytest.approx((1000.00 + 5882.35) / total)
    assert summ.loc["SECONDARY", "share_of_securities"] == pytest.approx(2000.00 / total)


def test_nav_bridge_keeps_baseline_and_adds_secondary_steps(tmp_path, synthetic_cfg):
    con = build(tmp_path, synthetic_cfg)
    b = con.execute("SELECT * FROM v_nav_evidence_bridge").fetchdf().set_index("step")
    nav = con.execute("SELECT * FROM v_nav_independent").fetchdf().iloc[0]
    assert list(b.index) == list(range(1, 10))
    assert b.loc[1, "nav_eur"] == pytest.approx(9900.00)
    assert b.loc[4, "nav_eur"] == pytest.approx(
        nav["independent_nav_eur"]
    )  # baseline unchanged by v2
    assert b.loc[1, "nav_eur"] + b.loc[2, "amount_eur"] + b.loc[3, "amount_eur"] == pytest.approx(
        b.loc[4, "nav_eur"]
    )
    assert b.loc[7, "nav_eur"] == pytest.approx(
        b.loc[4, "nav_eur"] + b.loc[5, "amount_eur"] + b.loc[6, "amount_eur"]
    )
    assert b.loc[5, "amount_eur"] == pytest.approx(0.0, abs=1e-9)  # 190.00 x 10 / 0.95 = 2,000.00
    assert b.loc[8, "amount_eur"] == pytest.approx(0.0)
    assert (b.loc[9, "range_low_eur"], b.loc[9, "range_high_eur"]) == pytest.approx(
        (-2.0 / 0.95, 1.0 / 0.95)
    )
