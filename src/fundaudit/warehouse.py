"""DuckDB audit warehouse.

Raw extractions, reference data and market data are loaded into typed tables;
all audit procedures are SQL views (``src/fundaudit/sql/*.sql``) executed in
file-name order. Monetary amounts extracted from the report are stored as
exact ``DECIMAL`` so that footing and control totals are cent-accurate.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from importlib import resources
from pathlib import Path

import duckdb
import pandas as pd

from fundaudit.config import Config

log = logging.getLogger(__name__)


def _decimal_scale(series: pd.Series) -> int | None:
    values = [v for v in series.dropna() if isinstance(v, Decimal)]
    if not values or len(values) != series.notna().sum():
        return None
    return max(max(-v.as_tuple().exponent, 0) for v in values)


def load_dataframe(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame) -> None:
    """Create ``table`` from ``df``; Decimal columns become exact DECIMAL(18, s)."""
    df = df.copy()
    casts = []
    for col in df.columns:
        scale = _decimal_scale(df[col]) if df[col].dtype == object else None
        if scale is not None:
            df[col] = df[col].map(
                lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)
            )
            casts.append(f'CAST("{col}" AS DECIMAL(18, {scale})) AS "{col}"')
        elif col.endswith("_date") or col == "as_of":
            # explicit DATE typing (also for empty frames, which pandas leaves untyped)
            df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d").astype("string")
            casts.append(f'CAST("{col}" AS DATE) AS "{col}"')
        else:
            casts.append(f'"{col}"')
    con.register("_staging", df)
    if df.columns.empty:
        raise ValueError(f"cannot load empty frame into {table}")
    con.execute(f'CREATE OR REPLACE TABLE "{table}" AS SELECT {", ".join(casts)} FROM _staging')
    con.unregister("_staging")


def parameters_frame(cfg: Config) -> pd.DataFrame:
    mat = cfg.materiality
    rows = [
        ("valuation_date", None, cfg.valuation_date.isoformat()),
        ("period_start", None, cfg.period_start.isoformat()),
        ("base_currency", None, cfg.base_currency),
        ("sub_fund", None, cfg.sub_fund),
        ("materiality_overall_pct", float(mat["overall_pct"]), mat.get("benchmark")),
        ("materiality_performance_pct", float(mat["performance_pct_of_overall"]), None),
        ("materiality_trivial_pct", float(mat["clearly_trivial_pct_of_overall"]), None),
    ]
    rows += [(name, float(value), None) for name, value in cfg.tolerances.items()]
    return pd.DataFrame(rows, columns=["name", "value", "text_value"])


CONTROL_DESCRIPTIONS = {
    "securities_market_value": "Securities portfolio at market value",
    "securities_acquisition_cost": "Securities acquisition cost",
    "cash_at_banks": "Cash at banks",
    "other_net_assets": "Other net assets/(liabilities)",
    "total_net_assets": "Total net assets",
}


def control_totals_frame(cfg: Config) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "control_key": k,
                "description": CONTROL_DESCRIPTIONS.get(k, k),
                "expected_eur": Decimal(f"{v:.2f}"),
            }
            for k, v in cfg.control_totals.items()
        ]
    )


def sql_scripts() -> list[tuple[str, str]]:
    folder = resources.files("fundaudit") / "sql"
    scripts = sorted(
        (f.name, f.read_text(encoding="utf-8")) for f in folder.iterdir() if f.name.endswith(".sql")
    )
    return scripts


def build_warehouse(
    cfg: Config,
    tables: dict[str, pd.DataFrame],
    db_path: Path | None = None,
) -> Path:
    """(Re)build the warehouse from scratch so every run is reproducible."""
    db_path = Path(db_path or cfg.warehouse)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", ".wal"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()

    con = duckdb.connect(str(db_path))
    try:
        all_tables = {
            **tables,
            "ref_parameters": parameters_frame(cfg),
            "ref_control_totals": control_totals_frame(cfg),
        }
        for name, df in all_tables.items():
            load_dataframe(con, name, df)
            log.debug("loaded %s (%d rows)", name, len(df))
        for name, sql in sql_scripts():
            log.info("Executing %s", name)
            con.execute(sql)
        con.execute("CHECKPOINT")
    finally:
        con.close()
    return db_path


def connect(db_path: Path, read_only: bool = True) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(db_path), read_only=read_only)


def query_df(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> pd.DataFrame:
    return con.execute(sql, params or []).fetchdf()
