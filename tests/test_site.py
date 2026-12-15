"""The static results page is built from the committed deliverables and shows their figures."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _builder():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_results_page_shows_the_published_figures(tmp_path):
    page = _builder().build(ROOT / "output", tmp_path).read_text(encoding="utf-8")
    for figure in (
        "334,577,833.77",
        "334,529,264.96",
        "−48,572.20",
        "+3.39",
        "−0.0145 %",
        "98.95 %",
    ):
        assert figure in page, figure
    with (ROOT / "output" / "independent_valuation.csv").open(encoding="utf-8") as f:
        holdings = list(csv.DictReader(f))
    assert page.count("data-status=") == len(holdings) == 71
    assert "Beazley" in page and "1,285.36" in page and "1,287.25" in page
    assert (
        "<script>" in page and "http://" not in page
    )  # self-contained: no external scripts or fonts


def test_number_formatting_uses_a_true_minus_sign():
    b = _builder()
    assert b.eur(-1234.5) == "−1,234.50"
    assert b.eur(3.391, sign=True) == "+3.39"
    assert b.pct(-0.000145, 4, True) == "−0.0145 %"
