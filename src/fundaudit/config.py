"""Engagement configuration loaded from ``config/fundaudit.toml``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "fundaudit.toml"


@dataclass(frozen=True)
class AnnualReportSource:
    url: str
    local_path: Path
    sha256: str
    pages_net_assets: int
    pages_operations: int
    pages_statistics: int
    pages_investments: tuple[int, ...]
    pages_classification: int
    pages_notes: tuple[int, ...]

    @property
    def sha256_pinned(self) -> bool:
        return len(self.sha256) == 64


@dataclass(frozen=True)
class Config:
    root: Path
    client: str
    sub_fund: str
    valuation_date: date
    period_start: date
    base_currency: str
    fund_type: str
    annual_report: AnnualReportSource
    ecb_base_url: str
    ecb_lookback_days: int
    yahoo_lookback_days: int
    yahoo_pause_seconds: float
    yahoo_max_retries: int
    security_master: Path
    manual_evidence: Path
    raw_market_dir: Path
    processed_dir: Path
    warehouse: Path
    output_dir: Path
    control_totals: dict[str, float]
    materiality: dict[str, Any]
    tolerances: dict[str, float]
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    def with_overrides(self, **paths: Path) -> "Config":
        """Return a copy with some output paths redirected (used by tests)."""
        values = {**self.__dict__, **{k: Path(v) for k, v in paths.items()}}
        return Config(**values)


def load_config(path: Path | str | None = None, root: Path | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG
    root = Path(root) if root else PROJECT_ROOT
    with path.open("rb") as handle:
        raw = tomllib.load(handle)

    eng = raw["engagement"]
    ar = raw["source"]["annual_report"]
    paths = raw["paths"]

    def p(rel: str) -> Path:
        candidate = Path(rel)
        return candidate if candidate.is_absolute() else root / candidate

    report = AnnualReportSource(
        url=ar["url"],
        local_path=p(ar["local_path"]),
        sha256=ar.get("sha256", ""),
        pages_net_assets=int(ar["pages_net_assets"]),
        pages_operations=int(ar["pages_operations"]),
        pages_statistics=int(ar["pages_statistics"]),
        pages_investments=tuple(int(x) for x in ar["pages_investments"]),
        pages_classification=int(ar["pages_classification"]),
        pages_notes=tuple(int(x) for x in ar["pages_notes"]),
    )
    return Config(
        root=root,
        client=eng["client"],
        sub_fund=eng["sub_fund"],
        valuation_date=date.fromisoformat(eng["valuation_date"]),
        period_start=date.fromisoformat(eng["period_start"]),
        base_currency=eng["base_currency"],
        fund_type=eng["fund_type"],
        annual_report=report,
        ecb_base_url=raw["source"]["ecb"]["base_url"],
        ecb_lookback_days=int(raw["source"]["ecb"]["lookback_days"]),
        yahoo_lookback_days=int(raw["source"]["yahoo"]["lookback_days"]),
        yahoo_pause_seconds=float(raw["source"]["yahoo"]["request_pause_seconds"]),
        yahoo_max_retries=int(raw["source"]["yahoo"]["max_retries"]),
        security_master=p(paths["security_master"]),
        manual_evidence=p(paths["manual_evidence"]),
        raw_market_dir=p(paths["raw_market_dir"]),
        processed_dir=p(paths["processed_dir"]),
        warehouse=p(paths["warehouse"]),
        output_dir=p(paths["output_dir"]),
        control_totals={k: float(v) for k, v in raw["control_totals"].items()},
        materiality=dict(raw["materiality"]),
        tolerances={k: float(v) for k, v in raw["tolerances"].items()},
        raw=raw,
    )
