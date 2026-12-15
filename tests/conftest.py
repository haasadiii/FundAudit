"""Shared fixtures.

* ``cfg`` — the engagement configuration.
* ``synthetic_tables`` — a hand-built three-holding fund whose every number is
  known in advance; used to unit-test the SQL audit procedures, including
  negative cases (controls must FAIL when the data is wrong).
* ``offline_run`` — the full pipeline on the real report and cached market data,
  written to a temporary directory (integration tests).
"""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pandas as pd
import pytest

from fundaudit.config import load_config
from fundaudit.reference.isin import is_valid_isin

ROOT = Path(__file__).resolve().parents[1]


DUCKDB_FIXTURES = {"build_synthetic", "offline_run"}
DUCKDB_MODULES = {"test_sql_procedures", "test_alt_evidence_sql"}


def pytest_collection_modifyitems(config, items):
    """Tag tests that need DuckDB so a reviewer without it can select the rest: -m 'not duckdb'."""
    for item in items:
        if (
            DUCKDB_FIXTURES & set(getattr(item, "fixturenames", ()))
            or item.module.__name__ in DUCKDB_MODULES
        ):
            item.add_marker(pytest.mark.duckdb)


@pytest.fixture(scope="session")
def cfg():
    return load_config()


def _has_real_sources(cfg) -> bool:
    raw = cfg.raw_market_dir
    return cfg.annual_report.local_path.exists() and all(
        (raw / f).exists()
        for f in ("yahoo_prices.csv", "yahoo_splits.csv", "yahoo_metadata.csv", "ecb_exr.csv")
    )


@pytest.fixture(scope="session")
def require_sources(cfg):
    if not _has_real_sources(cfg):
        pytest.skip("real sources not cached — run `fundaudit fetch` first")


@pytest.fixture(scope="session")
def offline_run(cfg, require_sources, tmp_path_factory):
    pytest.importorskip("duckdb")
    from fundaudit.pipeline import run_pipeline

    tmp = tmp_path_factory.mktemp("offline_run")
    return run_pipeline(
        cfg,
        offline=True,
        output_dir=tmp / "output",
        db_path=tmp / "warehouse.duckdb",
        processed_dir=tmp / "processed",
    )


@pytest.fixture(scope="session")
def extraction(cfg, require_sources):
    from fundaudit.extract.statements import extract_annual_report

    return extract_annual_report(cfg.annual_report.local_path, cfg.sub_fund)


# ---------------------------------------------------------------------------
# Synthetic fund
# ---------------------------------------------------------------------------
# Alpha SA  (EUR) 100 sh  MV 1,000.00  close published 5.00 after a 2:1 split on 01-Aug -> 10.00
# Beta Plc  (GBP) 1,000 sh MV 5,882.35  close 500 GBp, fund rate 0.85, ECB rate 0.86
# Gamma AG  (CHF) 10 sh   MV 2,000.00  no market data (-> NOT_VERIFIED); ECB CHF only on 29-Jun
# Cash 1,000.00 · receivable 117.65 · liabilities 100.00 · NAV 9,900.00 · 99 shares @ 100.00

SYN_CONTROLS = {
    "securities_market_value": 8882.35,
    "securities_acquisition_cost": 7300.00,
    "cash_at_banks": 1000.00,
    "other_net_assets": 17.65,
    "total_net_assets": 9900.00,
}


def _lineage(n: int, page: int = 1) -> dict:
    return {"page": page, "pdf_index": page, "line_no": n, "raw_line": f"synthetic line {n}"}


def synthetic_tables(
    drop_master: str | None = None,
    sector_override: dict | None = None,
    alt_evidence: str | None = None,
) -> dict[str, pd.DataFrame]:
    vd = date(2026, 6, 30)
    net_assets = pd.DataFrame(
        [
            {
                "order_no": 1,
                "section": "Assets",
                "line_item": "Securities portfolio at market value",
                "role": "asset_item",
                "amount_eur": D("8882.35"),
                **_lineage(1),
            },
            {
                "order_no": 2,
                "section": "Assets",
                "line_item": "Cash at banks",
                "role": "asset_item",
                "amount_eur": D("1000.00"),
                **_lineage(2),
            },
            {
                "order_no": 3,
                "section": "Assets",
                "line_item": "Receivable on sales of securities",
                "role": "asset_item",
                "amount_eur": D("117.65"),
                **_lineage(3),
            },
            {
                "order_no": 4,
                "section": "Assets",
                "line_item": "Total assets",
                "role": "total_assets",
                "amount_eur": D("10000.00"),
                **_lineage(4),
            },
            {
                "order_no": 5,
                "section": "Liabilities",
                "line_item": "Expenses payable",
                "role": "liability_item",
                "amount_eur": D("100.00"),
                **_lineage(5),
            },
            {
                "order_no": 6,
                "section": "Liabilities",
                "line_item": "Total liabilities",
                "role": "total_liabilities",
                "amount_eur": D("100.00"),
                **_lineage(6),
            },
            {
                "order_no": 7,
                "section": "Liabilities",
                "line_item": "Net assets at the end of the year",
                "role": "net_assets",
                "amount_eur": D("9900.00"),
                **_lineage(7),
            },
            {
                "order_no": 8,
                "section": "Share classes",
                "line_item": "Total net assets per share class breakdown",
                "role": "class_total",
                "amount_eur": D("9900.00"),
                **_lineage(8),
            },
        ]
    )
    share_classes = pd.DataFrame(
        [
            {
                "share_class": "A",
                "shares_outstanding": D("99.0000"),
                "currency": "EUR",
                "nav_per_share": D("100.00"),
                "net_assets_eur": D("9900.00"),
                **_lineage(9),
            }
        ]
    )
    ops_rows = [
        ("Income", "Dividends, net", "income_item", "100.00"),
        ("Income", "Total income", "total_income", "100.00"),
        ("Expenses", "Management fees", "expense_item", "40.00"),
        ("Expenses", "Total expenses", "total_expenses", "40.00"),
        ("Results and capital", "Net investment income", "result_line", "60.00"),
        (
            "Realised",
            "Net realised gain/(loss) - on securities portfolio",
            "realised_item",
            "10.00",
        ),
        ("Results and capital", "Realised result", "result_line", "70.00"),
        (
            "Unrealised",
            "Net variation of the unrealised gain/(loss) - on securities portfolio",
            "unrealised_item",
            "30.00",
        ),
        ("Results and capital", "Result of operations", "result_line", "100.00"),
        ("Results and capital", "Subscriptions", "result_line", "9000.00"),
        ("Results and capital", "Redemptions", "result_line", "-200.00"),
        ("Results and capital", "Total changes in net assets", "result_line", "8900.00"),
        (
            "Results and capital",
            "Total net assets at the beginning of the year",
            "result_line",
            "1000.00",
        ),
        (
            "Results and capital",
            "Total net assets at the end of the year",
            "result_line",
            "9900.00",
        ),
    ]
    operations = pd.DataFrame(
        [
            {
                "order_no": i + 1,
                "section": s,
                "line_item": li,
                "role": r,
                "amount_eur": D(a),
                **_lineage(20 + i, 2),
            }
            for i, (s, li, r, a) in enumerate(ops_rows)
        ]
    )
    tna = pd.DataFrame(
        [
            {
                "as_of": date(2025, 6, 30),
                "currency": "EUR",
                "total_net_assets": D("1000.00"),
                **_lineage(40, 3),
            },
            {"as_of": vd, "currency": "EUR", "total_net_assets": D("9900.00"), **_lineage(40, 3)},
        ]
    )
    nav_hist = pd.DataFrame(
        [
            {
                "as_of": date(2025, 6, 30),
                "share_class": "A",
                "currency": "EUR",
                "nav_per_share": D("95.00"),
                **_lineage(41, 3),
            },
            {
                "as_of": vd,
                "share_class": "A",
                "currency": "EUR",
                "nav_per_share": D("100.00"),
                **_lineage(41, 3),
            },
        ]
    )
    moves = pd.DataFrame(
        [
            {
                "share_class": "A",
                "opening_shares": D("10.0000"),
                "issued_shares": D("91.0000"),
                "redeemed_shares": D("-2.0000"),
                "closing_shares": D("99.0000"),
                **_lineage(42, 3),
            }
        ]
    )
    holdings = pd.DataFrame(
        [
            {
                "holding_id": "H001",
                "holding_no": 1,
                "asset_type": "Shares",
                "currency": "CHF",
                "quantity": D("10"),
                "description": "Gamma AG",
                "cost_eur": D("1500.00"),
                "market_value_eur": D("2000.00"),
                "pct_net_assets": D("20.20"),
                **_lineage(50, 4),
            },
            {
                "holding_id": "H002",
                "holding_no": 2,
                "asset_type": "Shares",
                "currency": "EUR",
                "quantity": D("100"),
                "description": "Alpha SA",
                "cost_eur": D("800.00"),
                "market_value_eur": D("1000.00"),
                "pct_net_assets": D("10.10"),
                **_lineage(51, 4),
            },
            {
                "holding_id": "H003",
                "holding_no": 3,
                "asset_type": "Shares",
                "currency": "GBP",
                "quantity": D("1000"),
                "description": "Beta Plc",
                "cost_eur": D("5000.00"),
                "market_value_eur": D("5882.35"),
                "pct_net_assets": D("59.42"),
                **_lineage(52, 4),
            },
        ]
    )
    subtotals = pd.DataFrame(
        columns=[
            "currency",
            "holdings_in_block",
            "cost_eur",
            "market_value_eur",
            "pct_net_assets",
            "page",
            "pdf_index",
            "line_no",
            "raw_line",
        ]
    )
    totals = pd.DataFrame(
        [
            {
                "line_item": "Total investments in securities",
                "cost_eur": D("7300.00"),
                "market_value_eur": D("8882.35"),
                "pct_net_assets": D("89.72"),
                **_lineage(60, 4),
            },
            {
                "line_item": "Cash at banks",
                "cost_eur": None,
                "market_value_eur": D("1000.00"),
                "pct_net_assets": D("10.10"),
                **_lineage(61, 4),
            },
            {
                "line_item": "Other net assets/(liabilities)",
                "cost_eur": None,
                "market_value_eur": D("17.65"),
                "pct_net_assets": D("0.18"),
                **_lineage(62, 4),
            },
            {
                "line_item": "Total",
                "cost_eur": None,
                "market_value_eur": D("9900.00"),
                "pct_net_assets": D("100.00"),
                **_lineage(63, 4),
            },
        ]
    )
    classification = pd.DataFrame(
        [
            {"classification": k, "bucket": b, "pct_net_assets": D(p), **_lineage(70, 5)}
            for k, b, p in [
                ("industrial", "Industrials", "59.42"),
                ("industrial", "Healthcare", "20.20"),
                ("industrial", "Financials", "10.10"),
                ("industrial", "Total", "89.72"),
                ("geographical", "United Kingdom", "59.42"),
                ("geographical", "Switzerland", "20.20"),
                ("geographical", "France", "10.10"),
                ("geographical", "Total", "89.72"),
            ]
        ]
    )
    fund_fx = pd.DataFrame(
        [
            {
                "base_currency": "EUR",
                "quote_currency": "CHF",
                "currency_name": "Swiss Franc",
                "rate": D("0.9500000"),
                "rate_decimals": 7,
                **_lineage(80, 6),
            },
            {
                "base_currency": "EUR",
                "quote_currency": "GBP",
                "currency_name": "Pound Sterling",
                "rate": D("0.8500000"),
                "rate_decimals": 7,
                **_lineage(81, 6),
            },
        ]
    )
    policies = pd.DataFrame(
        [
            {
                "note": "2 b)",
                "title": "Valuation of the securities portfolio",
                "text": "last available closing price",
                "page": 6,
            }
        ]
    )
    page_map = pd.DataFrame(
        [{"section": "net_assets", "printed_page": 1, "pdf_index": 1, "header": "SYNTHETIC"}]
    )
    unparsed = pd.DataFrame(columns=["region", "page", "pdf_index", "line_no", "raw_line"])

    sectors = {
        "Alpha SA": "Financials",
        "Beta Plc": "Industrials",
        "Gamma AG": "Healthcare",
        **(sector_override or {}),
    }
    master = pd.DataFrame(
        [
            {
                "currency": "EUR",
                "pdf_description": "Alpha SA",
                "isin": "FR0000120628",
                "yahoo_ticker": "ALPHA.PA",
                "exchange_mic": "XPAR",
                "quote_currency": "EUR",
                "price_multiplier": 1.0,
                "domicile_iso2": "FR",
                "domicile_name": "France",
                "sector": sectors["Alpha SA"],
                "mapping_method": "ANALYST",
                "manual_review_note": None,
            },
            {
                "currency": "GBP",
                "pdf_description": "Beta Plc",
                "isin": "GB0009895292",
                "yahoo_ticker": "BETA.L",
                "exchange_mic": "XLON",
                "quote_currency": "GBp",
                "price_multiplier": 0.01,
                "domicile_iso2": "GB",
                "domicile_name": "United Kingdom",
                "sector": sectors["Beta Plc"],
                "mapping_method": "ANALYST",
                "manual_review_note": None,
            },
            {
                "currency": "CHF",
                "pdf_description": "Gamma AG",
                "isin": "CH0012005267",
                "yahoo_ticker": "GAMMA.SW",
                "exchange_mic": "XSWX",
                "quote_currency": "CHF",
                "price_multiplier": 1.0,
                "domicile_iso2": "CH",
                "domicile_name": "Switzerland",
                "sector": sectors["Gamma AG"],
                "mapping_method": "ANALYST",
                "manual_review_note": None,
            },
        ]
    )
    if drop_master:
        master = master[master["pdf_description"] != drop_master]
    master["isin_checksum_valid"] = master["isin"].map(is_valid_isin)
    master["isin_country"] = master["isin"].str[:2]
    master["manual_review_note"] = master["manual_review_note"].astype("string")

    evidence = pd.DataFrame(
        columns=[
            "pdf_description",
            "currency",
            "evidence_type",
            "value",
            "value_currency",
            "evidence_date",
            "source",
            "url",
            "note",
            "prepared_on",
        ]
    )
    evidence["value"] = evidence["value"].astype("float64")
    sources = pd.DataFrame(
        [
            {
                "source": "synthetic",
                "kind": "test",
                "url": "n/a",
                "retrieved_at_utc": "n/a",
                "sha256": "n/a",
                "mode": "test",
                "records": 3,
            }
        ]
    )

    prices = pd.DataFrame(
        [
            {
                "ticker": "ALPHA.PA",
                "price_date": date(2026, 6, 29),
                "close": 4.75,
                "volume": 1000.0,
            },
            {
                "ticker": "ALPHA.PA",
                "price_date": date(2026, 6, 30),
                "close": 5.00,
                "volume": 1000.0,
            },
            {"ticker": "ALPHA.PA", "price_date": date(2026, 7, 1), "close": 5.50, "volume": 1000.0},
            {"ticker": "BETA.L", "price_date": date(2026, 6, 30), "close": 500.0, "volume": 5000.0},
        ]
    )
    for col in ("open", "high", "low", "adj_close", "dividend"):
        prices[col] = float("nan")
    splits = pd.DataFrame(
        [{"ticker": "ALPHA.PA", "split_date": date(2026, 8, 1), "split_ratio": 2.0}]
    )
    meta = pd.DataFrame(
        [
            {
                "ticker": "ALPHA.PA",
                "fetch_status": "OK",
                "fetch_error": None,
                "rows_returned": 3,
                "quote_currency_source": "EUR",
                "long_name": "Alpha S.A.",
                "exchange_code": "PAR",
            },
            {
                "ticker": "BETA.L",
                "fetch_status": "OK",
                "fetch_error": None,
                "rows_returned": 1,
                "quote_currency_source": "GBp",
                "long_name": "Beta PLC",
                "exchange_code": "LSE",
            },
            {
                "ticker": "GAMMA.SW",
                "fetch_status": "NO_DATA",
                "fetch_error": "no rows",
                "rows_returned": 0,
                "quote_currency_source": None,
                "long_name": None,
                "exchange_code": None,
            },
        ]
    )
    for col in ("fetch_error", "quote_currency_source", "long_name", "exchange_code"):
        meta[col] = meta[col].astype("string")
    ecb = pd.DataFrame(
        [
            {
                "series_key": "EXR.D.GBP.EUR.SP00.A",
                "currency": "GBP",
                "denominator": "EUR",
                "rate_date": vd,
                "rate": 0.86,
                "obs_status": "A",
                "title": "GBP",
            },
            {
                "series_key": "EXR.D.CHF.EUR.SP00.A",
                "currency": "CHF",
                "denominator": "EUR",
                "rate_date": date(2026, 6, 29),
                "rate": 0.95,
                "obs_status": "A",
                "title": "CHF",
            },
        ]
    )
    tables = {
        "pdf_page_map": page_map,
        "pdf_net_assets": net_assets,
        "pdf_share_classes": share_classes,
        "pdf_operations": operations,
        "pdf_tna_history": tna,
        "pdf_nav_history": nav_hist,
        "pdf_share_movements": moves,
        "pdf_holdings": holdings,
        "pdf_currency_subtotals": subtotals,
        "pdf_portfolio_totals": totals,
        "pdf_classification": classification,
        "pdf_fx_rates": fund_fx,
        "pdf_policies": policies,
        "pdf_unparsed_lines": unparsed,
        "ref_security_master": master,
        "ref_manual_evidence": evidence,
        "doc_sources": sources,
        "mkt_prices": prices,
        "mkt_splits": splits,
        "mkt_ticker_metadata": meta,
        "mkt_ecb_fx": ecb,
        "ref_corporate_events": synthetic_corporate_events(),
    }
    tables.update(synthetic_alt_evidence(alt_evidence))
    return tables


# Secondary evidence for Gamma AG (no primary close). Fund-implied price = 2,000.00 x 0.95 / 10 = 190.00 CHF.
#   secondary vendor close 190.00 CHF on 30-Jun · reliability sample ALPHA.PA (10.00 EUR, the pre-split close)
#   and BETA.L (500 GBp) both agree with the primary source · dealings on 30-Jun at 189.80-190.10 CHF
#   -> misstatement at range low 10 x (189.80 - 190.00) / 0.95 = -2.11, at range high +1.05
#   (clearly-trivial threshold of the synthetic fund: 5% x 0.5% x 9,900 = 2.475)
def synthetic_alt_evidence(
    variant: str | None = None, gamma_close: float = 190.00, carry_forward: bool = False
) -> dict[str, pd.DataFrame]:
    from fundaudit.market.alt_evidence import (
        DEALING_COLUMNS,
        INDEX_COLUMNS,
        PRICE_COLUMNS,
        SOURCE_COLUMNS,
        TARGET_COLUMNS,
        typed_frames,
    )

    frames = {
        "prices": pd.DataFrame(columns=PRICE_COLUMNS),
        "sources": pd.DataFrame(columns=SOURCE_COLUMNS),
        "index": pd.DataFrame(columns=INDEX_COLUMNS),
        "dealings": pd.DataFrame(columns=DEALING_COLUMNS),
    }
    targets = pd.DataFrame(columns=TARGET_COLUMNS)
    if variant == "gamma":
        vd = date(2026, 6, 30)

        def price(ticker, close, unit, d=vd, cf=False):
            return {
                "source": "SynVendor",
                "symbol": ticker.split(".")[0],
                "yahoo_ticker": ticker,
                "price_date": d,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 100.0,
                "quote_unit": unit,
                "carry_forward_flag": cf,
                "url": f"https://vendor.test/{ticker}",
                "page_sha256": "0" * 64,
                "retrieved_at_utc": "2026-12-01T00:00:00+00:00",
            }

        frames["prices"] = pd.DataFrame(
            [
                price("GAMMA.SW", gamma_close, "CHF", cf=carry_forward),
                price("GAMMA.SW", 188.0, "CHF", d=date(2026, 6, 29)),
                price("ALPHA.PA", 10.00, "EUR"),
                price("BETA.L", 500.0, "GBp"),
            ],
            columns=PRICE_COLUMNS,
        )
        frames["sources"] = pd.DataFrame(
            [
                {
                    "yahoo_ticker": t,
                    "symbol": t.split(".")[0],
                    "role": r,
                    "status": "FOUND",
                    "pages_fetched": 1,
                    "url": f"https://vendor.test/{t}",
                }
                for t, r in [
                    ("GAMMA.SW", "TARGET"),
                    ("ALPHA.PA", "RELIABILITY_SAMPLE"),
                    ("BETA.L", "RELIABILITY_SAMPLE"),
                ]
            ],
            columns=SOURCE_COLUMNS,
        )
        deal = [
            ("1001", "Fund One", "PURCHASE", 4.0, 189.80, 189.80, "CHF"),
            ("1001", "Fund One", "SALE", 6.0, 190.10, 190.10, "CHF"),
            ("1002", "Broker Two", "PURCHASE", 10.0, 190.00, 190.00, "CHF"),
            ("1003", "Fund Three", "PURCHASE", 99.0, 150.00, 150.00, "UNKNOWN"),
        ]  # unit unknown -> ignored
        frames["dealings"] = pd.DataFrame(
            [
                {
                    "announcement_id": a,
                    "currency": "CHF",
                    "pdf_description": "Gamma AG",
                    "form_type": "FORM_8_3",
                    "discloser": d,
                    "dealing_date": vd,
                    "side": side,
                    "quantity": q,
                    "price_high": hi,
                    "price_low": lo,
                    "price_unit": u,
                    "raw": "syn",
                }
                for a, d, side, q, hi, lo, u in deal
            ],
            columns=DEALING_COLUMNS,
        )
        targets = pd.DataFrame(
            [
                {
                    "currency": "CHF",
                    "pdf_description": "Gamma AG",
                    "yahoo_ticker": "GAMMA.SW",
                    "livecharts_symbol": "GAMMA",
                    "role": "TARGET",
                    "investegate_tidm": None,
                    "investegate_hint_page": None,
                    "note": "synthetic",
                },
                {
                    "currency": "EUR",
                    "pdf_description": "Alpha SA",
                    "yahoo_ticker": "ALPHA.PA",
                    "livecharts_symbol": "ALPHA",
                    "role": "RELIABILITY_SAMPLE",
                    "investegate_tidm": None,
                    "investegate_hint_page": None,
                    "note": None,
                },
                {
                    "currency": "GBP",
                    "pdf_description": "Beta Plc",
                    "yahoo_ticker": "BETA.L",
                    "livecharts_symbol": "BETA",
                    "role": "RELIABILITY_SAMPLE",
                    "investegate_tidm": None,
                    "investegate_hint_page": None,
                    "note": None,
                },
            ],
            columns=TARGET_COLUMNS,
        )
    elif variant is not None:
        raise ValueError(variant)
    return typed_frames(frames, targets)


def synthetic_corporate_events() -> pd.DataFrame:
    cols = [
        "pdf_description",
        "isin",
        "new_isin",
        "event_date",
        "event_type",
        "description",
        "source",
        "url",
    ]
    df = pd.DataFrame(
        [
            {
                "pdf_description": "Gamma AG",
                "isin": "CH0012005267",
                "new_isin": "",
                "event_date": "2026-09-30",
                "event_type": "CANCELLATION",
                "description": "synthetic delisting",
                "source": "synthetic",
                "url": "n/a",
            }
        ],
        columns=cols,
    )
    df = df.astype("string")
    df["event_date"] = pd.to_datetime(df["event_date"]).dt.date
    return df


@pytest.fixture
def synthetic_cfg(cfg):
    return dataclasses.replace(cfg, control_totals=dict(SYN_CONTROLS))


@pytest.fixture
def build_synthetic(tmp_path, synthetic_cfg):
    """Factory: build a synthetic warehouse, optionally mutating inputs first."""
    duckdb = pytest.importorskip("duckdb")

    from fundaudit.warehouse import build_warehouse

    def _build(cfg=None, **kwargs):
        db = build_warehouse(
            cfg or synthetic_cfg, synthetic_tables(**kwargs), tmp_path / "syn.duckdb"
        )
        return duckdb.connect(str(db), read_only=True)

    return _build
