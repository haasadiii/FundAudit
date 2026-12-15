"""End-to-end orchestration: acquire -> extract -> map -> price -> warehouse -> report."""

from __future__ import annotations

import logging
import platform
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from importlib import metadata
from pathlib import Path

import pandas as pd

from fundaudit import __version__
from fundaudit.config import Config
from fundaudit.extract.statements import ExtractionResult, extract_annual_report
from fundaudit.market.alt_evidence import (
    fetch_alt_evidence,
    load_targets,
)
from fundaudit.market.alt_evidence import typed_frames as alt_typed_frames
from fundaudit.market.ecb import fetch_ecb_rates
from fundaudit.market.yahoo import fetch_yahoo
from fundaudit.reference.security_master import load_manual_evidence, load_security_master
from fundaudit.results import AuditResults, load_results
from fundaudit.sources import ensure_annual_report
from fundaudit.utils.files import sha256_file, write_json
from fundaudit.warehouse import build_warehouse

log = logging.getLogger(__name__)

PACKAGES = ["pandas", "duckdb", "pdfplumber", "yfinance", "requests", "openpyxl", "streamlit"]


@dataclass
class RunResult:
    run_id: str
    db_path: Path
    output_dir: Path
    results: AuditResults
    outputs: dict[str, Path] = field(default_factory=dict)
    extraction_warnings: list[str] = field(default_factory=list)
    validation_summary: dict = field(default_factory=dict)

    @property
    def headline(self) -> dict:
        return self.results.headline()


def _expected_pages(cfg: Config) -> dict[str, tuple[int, ...]]:
    ar = cfg.annual_report
    return {
        "net_assets": (ar.pages_net_assets,),
        "operations": (ar.pages_operations,),
        "statistics": (ar.pages_statistics,),
        "investments": ar.pages_investments,
        "classification": (ar.pages_classification,),
        "notes": ar.pages_notes,
    }


def _typed_market_frames(
    prices: pd.DataFrame, splits: pd.DataFrame, meta: pd.DataFrame, ecb: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    prices = prices.copy()
    prices["price_date"] = pd.to_datetime(prices["price_date"]).dt.date
    for col in ("open", "high", "low", "close", "adj_close", "volume", "dividend"):
        prices[col] = pd.to_numeric(prices[col], errors="coerce").astype("float64")
    splits = splits.copy()
    splits["split_date"] = pd.to_datetime(splits["split_date"]).dt.date
    splits["split_ratio"] = pd.to_numeric(splits["split_ratio"], errors="coerce").astype("float64")
    splits["ticker"] = splits["ticker"].astype("string")
    meta = meta.copy()
    for col in (
        "fetch_error",
        "quote_currency_source",
        "exchange_code",
        "exchange_name",
        "long_name",
        "short_name",
        "instrument_type",
        "exchange_timezone",
    ):
        if col in meta:
            meta[col] = meta[col].astype("string")
    ecb = ecb.copy()
    ecb["rate_date"] = pd.to_datetime(ecb["rate_date"]).dt.date
    return {
        "mkt_prices": prices,
        "mkt_splits": splits,
        "mkt_ticker_metadata": meta,
        "mkt_ecb_fx": ecb,
    }


def _write_processed(cfg: Config, extraction: ExtractionResult, processed_dir: Path) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    for name, df in extraction.tables().items():
        df.to_csv(processed_dir / f"{name}.csv", index=False)


def run_pipeline(
    cfg: Config,
    offline: bool = False,
    output_dir: Path | None = None,
    db_path: Path | None = None,
    processed_dir: Path | None = None,
    run_date: date | None = None,
    write_reports: bool = True,
) -> RunResult:
    started = datetime.now(UTC)
    run_id = started.strftime("%Y%m%dT%H%M%SZ")
    output_dir = Path(output_dir or cfg.output_dir)
    processed_dir = Path(processed_dir or cfg.processed_dir)
    log.info("FundAudit run %s (%s mode)", run_id, "offline" if offline else "live")

    # 1. Source document
    report_prov = ensure_annual_report(cfg, offline=offline)

    # 2. Extraction
    extraction = extract_annual_report(
        cfg.annual_report.local_path, cfg.sub_fund, _expected_pages(cfg)
    )
    holdings = extraction.holdings
    log.info("Extracted %d holdings, MV %s", len(holdings), holdings["market_value_eur"].sum())

    # 3. Reference data
    master = load_security_master(cfg.security_master)
    evidence = load_manual_evidence(cfg.manual_evidence)
    keys = set(zip(holdings["currency"], holdings["description"]))
    master_keys = set(zip(master["currency"], master["pdf_description"]))
    if keys - master_keys:
        log.warning("Holdings without security-master mapping: %s", sorted(keys - master_keys))
    if master_keys - keys:
        log.warning(
            "Security-master rows not held at valuation date: %s", sorted(master_keys - keys)
        )
    mapped = master[[k in keys for k in zip(master["currency"], master["pdf_description"])]]

    # 4. Market data
    tickers = sorted(mapped["yahoo_ticker"].dropna().unique())
    prices, splits, meta, yahoo_prov = fetch_yahoo(cfg, tickers, offline=offline, run_date=run_date)
    fx_currencies = set(holdings["currency"]) | set(
        extraction.fx_rates.loc[
            extraction.fx_rates["base_currency"] == cfg.base_currency, "quote_currency"
        ]
    )
    ecb, ecb_prov = fetch_ecb_rates(cfg, sorted(fx_currencies), offline=offline)

    # 4b. Secondary price evidence for holdings without a primary-source close
    alt_targets = load_targets(cfg)
    alt_frames, alt_prov = fetch_alt_evidence(cfg, offline=offline)

    sources = pd.DataFrame(
        [
            {
                "source": "Annual report (audited) — LUXFUNDS 30.06.2026",
                "kind": "pdf",
                "url": report_prov.get("url"),
                "retrieved_at_utc": report_prov.get("retrieved_at_utc"),
                "sha256": report_prov.get("sha256"),
                "mode": "offline-cache" if offline else "live",
                "records": len(holdings),
            },
            {
                "source": "Yahoo Finance (yfinance) closing prices",
                "kind": "market_prices",
                "url": "https://finance.yahoo.com",
                "retrieved_at_utc": yahoo_prov.get("retrieved_at_utc"),
                "sha256": _yahoo_fingerprint(yahoo_prov),
                "mode": yahoo_prov.get("mode"),
                "records": len(prices),
            },
            {
                "source": "ECB euro foreign exchange reference rates (EXR)",
                "kind": "fx_rates",
                "url": ecb_prov.get("url"),
                "retrieved_at_utc": ecb_prov.get("retrieved_at_utc"),
                "sha256": ecb_prov.get("sha256"),
                "mode": ecb_prov.get("mode"),
                "records": len(ecb),
            },
            {
                "source": "LiveCharts end-of-day history (secondary vendor, reliability-tested)",
                "kind": "secondary_prices",
                "url": "https://www.livecharts.co.uk",
                "retrieved_at_utc": alt_prov.get("retrieved_at_utc"),
                "sha256": (alt_prov.get("sha256") or {}).get("secondary_prices.csv", ""),
                "mode": alt_prov.get("mode"),
                "records": len(alt_frames["prices"]),
            },
            {
                "source": "Takeover Code Form 8 dealing disclosures (RNS via Investegate)",
                "kind": "dealing_disclosures",
                "url": "https://www.investegate.co.uk",
                "retrieved_at_utc": alt_prov.get("retrieved_at_utc"),
                "sha256": (alt_prov.get("sha256") or {}).get("dealing_disclosures.csv", ""),
                "mode": alt_prov.get("mode"),
                "records": len(alt_frames["dealings"]),
            },
        ]
    )

    # 5. Warehouse
    tables = {
        **extraction.tables(),
        "ref_security_master": master,
        "ref_manual_evidence": evidence,
        "doc_sources": sources,
        **_typed_market_frames(prices, splits, meta, ecb),
        **alt_typed_frames(alt_frames, alt_targets),
        "ref_corporate_events": _corporate_events(cfg),
    }
    db = build_warehouse(cfg, tables, db_path)
    _write_processed(cfg, extraction, processed_dir)
    results = load_results(db)
    result = RunResult(
        run_id=run_id,
        db_path=db,
        output_dir=output_dir,
        results=results,
        extraction_warnings=extraction.warnings,
    )

    # 6. Deliverables
    if write_reports:
        from fundaudit.reporting.memo import write_memo
        from fundaudit.reporting.workpaper import write_workpaper

        output_dir.mkdir(parents=True, exist_ok=True)
        stem = f"FundAudit_{cfg.sub_fund.replace('LUXFUNDS - ', '').replace(' ', '')}_{cfg.valuation_date:%Y%m%d}"
        exc_path = output_dir / "exceptions.csv"
        results["exceptions"].to_csv(exc_path, index=False)
        result.outputs["exceptions"] = exc_path
        val_path = output_dir / "independent_valuation.csv"
        results["valuation"].to_csv(val_path, index=False)
        result.outputs["valuation"] = val_path
        for key, name in (
            ("alt_evidence", "price_evidence.csv"),
            ("nav_bridge", "nav_evidence_bridge.csv"),
        ):
            path = output_dir / name
            results[key].to_csv(path, index=False)
            result.outputs[key] = path

        # Independent re-performance (pure Python, no DuckDB) — reconciles to the SQL results
        from fundaudit.reporting.validation_report import write_validation_report
        from fundaudit.validation.reperform import ValidationInputs, run_validation, summarise

        validation = run_validation(
            ValidationInputs.from_results(cfg, results, processed_dir=processed_dir)
        )
        results.frames["validation"] = validation
        result.outputs.update(write_validation_report(cfg, validation, output_dir, run_id))
        result.validation_summary = summarise(validation)

        result.outputs["workpaper"] = write_workpaper(
            cfg, results, output_dir / f"{stem}_workpaper.xlsx", run_id
        )
        result.outputs["memo"] = write_memo(cfg, results, output_dir / "audit_summary.md", run_id)

        manifest = {
            "run_id": run_id,
            "fundaudit_version": __version__,
            "mode": "offline" if offline else "live",
            "started_utc": started.isoformat(timespec="seconds"),
            "finished_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "packages": {p: _version(p) for p in PACKAGES},
            "config_sha256": sha256_file(cfg.root / "config" / "fundaudit.toml")
            if (cfg.root / "config" / "fundaudit.toml").exists()
            else None,
            "sources": sources.to_dict(orient="records"),
            "extraction_warnings": extraction.warnings,
            "headline": results.headline(),
            "independent_validation": result.validation_summary,
            "outputs": {
                k: str(v.relative_to(cfg.root)) if v.is_relative_to(cfg.root) else str(v)
                for k, v in result.outputs.items()
            },
        }
        manifest_path = output_dir / "run_manifest.json"
        write_json(manifest_path, manifest)
        result.outputs["manifest"] = manifest_path

    log.info(
        "Run %s complete: %s",
        run_id,
        {
            k: v
            for k, v in results.headline().items()
            if k.endswith("_status") or k.startswith("exceptions")
        },
    )
    return result


def _corporate_events(cfg: Config) -> pd.DataFrame:
    """Analyst-maintained register of identifier changes and takeover / delisting events."""
    path = cfg.security_master.parent / "corporate_events.csv"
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
    df = (
        pd.read_csv(path, dtype=str, keep_default_na=False)
        if path.exists()
        else pd.DataFrame(columns=cols)
    )
    df = df[cols].astype("string")
    df["event_date"] = pd.to_datetime(df["event_date"]).dt.date
    return df


def _yahoo_fingerprint(provenance: dict) -> str:
    """Single fingerprint for the Yahoo cache: SHA-256 of the price file."""
    hashes = provenance.get("sha256", {})
    if isinstance(hashes, dict):
        return hashes.get("yahoo_prices.csv", "")
    return str(hashes or "")


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "not installed"
