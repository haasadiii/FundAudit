"""Independent re-performance (``fundaudit.validation``).

The module is a second implementation of the method in pure Python. It must
(1) run without DuckDB, (2) agree with the SQL warehouse on the real
engagement, and (3) FAIL when the warehouse result is wrong. A check that
cannot fail provides no assurance.
"""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fundaudit.validation.reperform import isin_valid, name_match, normalise_name, rel_status

ROOT = Path(__file__).resolve().parents[1]

BLOCK_DUCKDB = "import sys; sys.modules['duckdb'] = None\n"


# --- helpers re-implemented independently of the SQL macros -----------------------
@pytest.mark.parametrize(
    "isin, ok",
    [
        ("GB00BYQ0JC66", True),
        ("CH1499059983", True),
        ("FR0000120271", True),
        ("GB00BYQ0JC67", False),
        ("gb00byq0jc66", False),
        ("GB00BYQ0JC6", False),
        ("", False),
    ],
)
def test_isin_check_digit(isin, ok):
    assert isin_valid(isin) is ok


@pytest.mark.parametrize(
    "pdf, source",
    [
        ("Hermes Intl", "Hermès International"),
        ("Beazley Plc", "BEAZLEY PLC ORD 5P"),
        ("Roche Holding Ltd Partizsch", "Roche Holding AG"),
    ],
)
def test_issuer_names_match_after_normalisation(pdf, source):
    ratio, contained = name_match(pdf, source)
    assert contained or ratio >= 0.85, (normalise_name(pdf), normalise_name(source), ratio)


def test_different_issuers_do_not_match():
    ratio, contained = name_match("Alpha SA", "Beta Plc")
    assert not contained and ratio < 0.5


@pytest.mark.parametrize(
    "rd, status",
    [
        (0.0, "AGREED"),
        (0.0010, "AGREED"),
        (-0.0010, "AGREED"),
        (0.0011, "WITHIN_TOLERANCE"),
        (0.0050, "WITHIN_TOLERANCE"),
        (-0.0051, "EXCEPTION"),
        (None, "NOT_VERIFIED"),
        (float("nan"), "NOT_VERIFIED"),
    ],
)
def test_rel_status_boundaries(rd, status):
    assert rel_status(rd, 0.0010, 0.0050) == status


def test_validation_and_cli_import_without_duckdb():
    code = BLOCK_DUCKDB + (
        "import fundaudit.validation.reperform, fundaudit.reporting.validation_report, fundaudit.cli\n"
        "import importlib.util; assert importlib.util.find_spec('duckdb') is None or sys.modules['duckdb'] is None\n"
        "print('ok')"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


# --- real engagement (integration) ----------------------------------------------------
@pytest.mark.integration
def test_reperformance_agrees_with_sql(offline_run):
    df = offline_run.results["validation"]
    counts = df["status"].value_counts().to_dict()
    assert counts.get("FAIL", 0) == 0, df[df["status"] == "FAIL"][["check_id", "actual", "detail"]]
    assert df["check_id"].is_unique
    areas = set(df["area"])
    for area in (
        "Portfolio completeness",
        "Portfolio valuation",
        "Price/FX decomposition",
        "NAV reconciliation",
        "Valuation date alignment",
        "Missing and stale prices",
        "Historical market prices",
        "FX conventions",
        "GBP vs GBp",
        "Corporate actions and splits",
        "Materiality",
        "Security identifier mapping",
        "Alternative price evidence",
    ):
        assert area in areas, area
    # the only caveat on this engagement: TotalEnergies went ex-dividend on the valuation date
    warns = df[df["status"] == "WARN"]["check_id"].tolist()
    assert warns == ["CA-02"]
    assert "TTE.PA" in df.set_index("check_id").loc["CA-02", "actual"]


@pytest.mark.integration
def test_second_pdf_extraction_finds_every_holding(offline_run):
    row = offline_run.results["validation"].set_index("check_id").loc["COMP-06"]
    assert row["status"] == "PASS", row["actual"]
    assert "71" in row["actual"]


@pytest.mark.integration
def test_reperformance_fails_when_the_warehouse_is_wrong(offline_run, cfg):
    from fundaudit.validation.reperform import ValidationInputs, run_validation

    inputs = ValidationInputs.from_results(
        cfg, offline_run.results, processed_dir=offline_run.output_dir.parent / "processed"
    )
    val = inputs.sql_valuation.copy()
    i = val.index[val["independent_mv_eur"].notna()][0]
    val.loc[i, "independent_mv_eur"] = (
        val.loc[i, "independent_mv_eur"] + 100.0
    )  # a wrong SQL market value
    headline = {
        **inputs.sql_headline,
        "independent_nav_eur": inputs.sql_headline["independent_nav_eur"] + 100.0,
    }
    df = run_validation(
        dataclasses.replace(inputs, sql_valuation=val, sql_headline=headline)
    ).set_index("check_id")
    assert df.loc["VAL-02", "status"] == "FAIL"
    assert df.loc["NAV-02", "status"] == "FAIL"


@pytest.mark.integration
def test_validate_from_files_without_duckdb(offline_run):
    """The deliverables alone are enough to re-perform the method — no DuckDB, no warehouse."""
    out_dir = offline_run.output_dir
    processed = out_dir.parent / "processed"
    code = BLOCK_DUCKDB + (
        "from pathlib import Path\n"
        "from fundaudit.config import load_config\n"
        "from fundaudit.validation.reperform import ValidationInputs, run_validation, summarise\n"
        f"df = run_validation(ValidationInputs.from_files(load_config(), output_dir=Path({str(out_dir)!r}), processed_dir=Path({str(processed)!r})))\n"
        "import json; print(json.dumps(summarise(df)))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=600
    )
    assert out.returncode == 0, out.stderr[-2000:]
    summary = json.loads(out.stdout.strip().splitlines()[-1])
    assert summary == offline_run.validation_summary


def test_validate_refuses_to_run_without_cached_market_data(cfg, tmp_path, monkeypatch, capsys):
    """Without the raw prices, checks could pass vacuously: validate must stop and keep the published results."""
    import shutil

    from fundaudit import cli

    out_dir = tmp_path / "output"
    shutil.copytree(cfg.output_dir, out_dir)
    before = {p.name: p.read_bytes() for p in out_dir.iterdir() if p.is_file()}
    empty_raw = tmp_path / "raw" / "market"
    empty_raw.mkdir(parents=True)
    monkeypatch.setattr(
        cli, "load_config", lambda path=None: cfg.with_overrides(raw_market_dir=empty_raw)
    )

    assert cli.main(["validate", "--output-dir", str(out_dir)]) == 2
    assert "yahoo_prices.csv" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in out_dir.iterdir() if p.is_file()} == before


def test_missing_market_data_lists_every_absent_file(cfg, tmp_path):
    from fundaudit.validation.reperform import ValidationInputs

    inputs = ValidationInputs.from_files(cfg.with_overrides(raw_market_dir=tmp_path))
    assert inputs.missing_market_data() == list(ValidationInputs.REQUIRED_MARKET_FILES)
