"""Audit procedures (SQL views) tested on a synthetic fund with known answers.

Negative tests matter as much as positive ones: a control that cannot fail
provides no assurance.
"""

import dataclasses

import pytest
from conftest import SYN_CONTROLS


def one(con, sql):
    return con.execute(sql).fetchdf()


# --- positive path -----------------------------------------------------------
def test_control_totals_pass(build_synthetic):
    con = build_synthetic()
    df = one(con, "SELECT control_id, status FROM v_control_reconciliation")
    assert (df["status"] == "PASS").all(), df


def test_casting_checks_pass(build_synthetic):
    con = build_synthetic()
    df = one(con, "SELECT check_id, status, difference FROM v_casting_checks")
    assert (df["status"] == "PASS").all(), df[df["status"] != "PASS"]


def test_price_selection_last_on_or_before_and_split_reversal(build_synthetic):
    con = build_synthetic()
    row = one(con, "SELECT * FROM v_price_selected WHERE ticker = 'ALPHA.PA'").iloc[0]
    assert str(row["price_date"])[:10] == "2026-06-30"  # not the 01-Jul close
    assert row["close_as_published"] == pytest.approx(5.00)  # Yahoo shows split-adjusted close
    assert row["split_factor_post_valuation"] == pytest.approx(2.0)
    assert row["close_as_at_valuation"] == pytest.approx(10.00)


def test_gbp_pence_multiplier_and_fx_decomposition(build_synthetic):
    con = build_synthetic()
    beta = one(con, "SELECT * FROM v_independent_valuation WHERE description = 'Beta Plc'").iloc[0]
    assert beta["independent_price_local"] == pytest.approx(5.00)  # 500 GBp x 0.01
    assert beta["price_status"] == "AGREED"
    assert beta["independent_mv_eur"] == pytest.approx(5000 / 0.86, abs=1e-6)
    assert beta["fx_effect_eur"] == pytest.approx(5000 * (1 / 0.86 - 1 / 0.85), abs=1e-6)
    # identity: price effect + FX effect = total valuation difference
    assert beta["price_effect_eur"] + beta["fx_effect_eur"] == pytest.approx(
        beta["valuation_diff_eur"], abs=1e-9
    )


def test_decomposition_identity_all_holdings(build_synthetic):
    con = build_synthetic()
    df = one(con, "SELECT * FROM v_independent_valuation WHERE independent_mv_eur IS NOT NULL")
    assert (
        (df["price_effect_eur"] + df["fx_effect_eur"] - df["valuation_diff_eur"]).abs() < 1e-8
    ).all()


def test_missing_price_is_not_verified_never_dropped(build_synthetic):
    con = build_synthetic()
    gamma = one(con, "SELECT * FROM v_independent_valuation WHERE description = 'Gamma AG'").iloc[0]
    assert gamma["price_status"] == "NOT_VERIFIED"
    assert gamma["alternative_procedure_result"] == "NO_ALTERNATIVE_EVIDENCE"
    nav = one(con, "SELECT * FROM v_nav_independent").iloc[0]
    assert nav["unverified_securities_eur"] == pytest.approx(2000.00)
    assert nav["unverified_holdings"] == 1
    exc = one(con, "SELECT * FROM v_exceptions WHERE area = 'Valuation' AND ref = 'H001'")
    assert (
        exc.iloc[0]["severity"] == "HIGH"
    )  # 2,000 > performance materiality (~37) and uncorroborated


def test_fx_holiday_fallback_uses_previous_fixing(build_synthetic):
    con = build_synthetic()
    chf = one(con, "SELECT * FROM v_fx_selected WHERE currency = 'CHF'").iloc[0]
    assert str(chf["rate_date"])[:10] == "2026-06-29"
    assert chf["rate_age_days"] == 1


def test_fx_rate_difference_above_threshold_is_exception(build_synthetic):
    con = build_synthetic()
    gbp = one(con, "SELECT * FROM v_fx_comparison WHERE currency = 'GBP'").iloc[0]
    assert gbp["diff_bp"] == pytest.approx((0.86 / 0.85 - 1) * 10000)
    assert gbp["status"] == "EXCEPTION"
    assert not one(con, "SELECT * FROM v_exceptions WHERE area = 'FX' AND ref = 'GBP'").empty


def test_nav_per_share_recalculation(build_synthetic):
    con = build_synthetic()
    row = one(con, "SELECT * FROM v_nav_per_share").iloc[0]
    assert row["recalculated_nav_per_share_2dp"] == pytest.approx(100.00)
    assert row["recalculation_status"] == "PASS"
    assert row["nav_return_1y"] == pytest.approx(100 / 95 - 1)


def test_name_normalisation(build_synthetic):
    con = build_synthetic()
    assert con.execute(
        "SELECT norm_name('Co Financière Richemont SA') = norm_name('Compagnie Financière Richemont SA')"
    ).fetchone()[0]
    assert con.execute(
        "SELECT norm_name('ASML Holding NV') = norm_name('ASML Holding N.V.')"
    ).fetchone()[0]


@pytest.mark.parametrize(
    "x, expected",
    [
        (0.0, "AGREED"),
        (0.0010, "AGREED"),
        (-0.0011, "WITHIN_TOLERANCE"),
        (0.0050, "WITHIN_TOLERANCE"),
        (0.0051, "EXCEPTION"),
        (None, "NOT_VERIFIED"),
    ],
)
def test_rel_status_boundaries(build_synthetic, x, expected):
    con = build_synthetic()
    assert (
        con.execute("SELECT rel_status(?::DOUBLE, 0.0010, 0.0050)", [x]).fetchone()[0] == expected
    )


# --- negative path: controls must detect errors ------------------------------
def test_wrong_control_total_fails(build_synthetic, synthetic_cfg):
    bad = dataclasses.replace(
        synthetic_cfg, control_totals={**SYN_CONTROLS, "total_net_assets": 9900.01}
    )
    con = build_synthetic(cfg=bad)
    df = one(con, "SELECT control_id, status FROM v_control_reconciliation").set_index("control_id")
    assert df.loc["CT5", "status"] == "FAIL"
    assert df.drop("CT5")["status"].eq("PASS").all()
    assert not one(con, "SELECT * FROM v_exceptions WHERE area = 'Control totals'").empty


def test_unmapped_holding_is_flagged(build_synthetic):
    con = build_synthetic(drop_master="Alpha SA")
    row = one(con, "SELECT * FROM v_mapping_verification WHERE description = 'Alpha SA'").iloc[0]
    assert row["verification_status"] == "UNMAPPED"
    assert (
        one(
            con, "SELECT price_status FROM v_independent_valuation WHERE description = 'Alpha SA'"
        ).iloc[0, 0]
        == "UNMAPPED"
    )


def test_wrong_sector_breaks_classification(build_synthetic):
    con = build_synthetic(sector_override={"Alpha SA": "Healthcare"})
    df = one(con, "SELECT * FROM v_classification_recon WHERE classification = 'industrial'")
    assert (df["status"] != "PASS").any()
