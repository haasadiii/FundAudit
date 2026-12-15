"""Command-line interface.

fundaudit fetch            # download report + market data (live) and cache them
fundaudit run              # full live run: fetch, extract, test, report
fundaudit run --offline    # deterministic re-run from cached sources
fundaudit extract          # extraction only -> data/processed/*.csv
fundaudit validate         # independent re-performance of a finished run (no DuckDB)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from fundaudit.config import load_config


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    for noisy in ("yfinance", "urllib3", "peewee", "pdfminer"):
        logging.getLogger(noisy).setLevel(logging.ERROR)


def _fmt_eur(x: float) -> str:
    return f"EUR {x:,.2f}"


def print_headline(h: dict) -> None:
    print("\n=== FundAudit headline results ===")
    print(f"Control totals          : {h['controls_passed']}/{h['controls_total']} PASS")
    print(f"Casting / cross-casting : {h['casting_passed']}/{h['casting_total']} PASS")
    print(f"Holdings priced         : {h['holdings']} — {h['price_status_counts']}")
    print(f"Coverage by value       : {h['coverage_by_value']:.2%}")
    print(f"FX rates vs ECB         : {h['fx_status_counts']}")
    print(f"Mapping verification    : {h['mapping_status_counts']}")
    print(
        f"Classification recon    : {h['classification_passed']}/{h['classification_total']} PASS"
    )
    print(f"NAV per share recalc    : {h['navps_recalc_passed']}/{h['share_classes']} PASS")
    print(f"Reported NAV            : {_fmt_eur(h['reported_nav_eur'])}")
    print(f"Independent NAV         : {_fmt_eur(h['independent_nav_eur'])}")
    print(
        f"Difference              : {_fmt_eur(h['nav_diff_eur'])} ({h['nav_rel_diff']:.4%}) -> {h['materiality_assessment']}"
    )
    print(
        f"  of which price effect : {_fmt_eur(h['price_effect_eur'])} -> {h['pricing_difference_assessment']}"
    )
    print(f"  of which FX effect    : {_fmt_eur(h['fx_effect_eur'])}")
    print(
        f"Unverified securities   : {_fmt_eur(h['unverified_securities_eur'])} ({h['unverified_holdings']} holding(s)) -> {h['unverified_exposure_assessment']}"
    )
    print(f"NAV error threshold     : {h['nav_error_threshold_status']}")
    print(f"Exceptions / open items : {h['exceptions_total']} {h['exceptions_by_severity']}")
    if "evidence_tier_holdings" in h:
        t = h["evidence_tier_holdings"]
        print("--- price evidence hierarchy (v2) ---")
        print(
            f"Evidence tiers          : primary {t.get('PRIMARY', 0)}, secondary {t.get('SECONDARY', 0)}, none {t.get('NONE', 0)}"
        )
        print(
            f"Coverage, primary only  : {h['coverage_primary_by_value']:.2%} (secondary {h['coverage_secondary_by_value']:.2%}, reported separately)"
        )
        print(
            f"Secondary vendor test   : {h['secondary_vendor_agreed']}/{h['secondary_vendor_compared']} agree -> {h['secondary_vendor_reliability']}"
        )
        if h.get("independent_nav_incl_secondary_eur") is not None:
            print(f"NAV incl. secondary     : {_fmt_eur(h['independent_nav_incl_secondary_eur'])}")
        lo, hi = h.get("secondary_misstatement_range_eur") or [None, None]
        if lo is not None:
            print(
                f"Bounded misstatement    : {_fmt_eur(lo)} .. {_fmt_eur(hi)} (Form 8 dealing range)"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fundaudit", description="Automated fund valuation & NAV testing"
    )
    parser.add_argument("--config", type=Path, default=None, help="path to fundaudit.toml")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the full pipeline")
    run.add_argument(
        "--offline", action="store_true", help="use cached sources in data/raw (no network)"
    )
    run.add_argument("--json", action="store_true", help="print headline as JSON")

    sub.add_parser("fetch", help="download and cache all sources")
    sub.add_parser("extract", help="extract statements from the PDF to data/processed")
    val = sub.add_parser(
        "validate", help="independent re-performance of the last run (pure Python, no DuckDB)"
    )
    val.add_argument(
        "--output-dir", type=Path, default=None, help="directory with the run's deliverables"
    )

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    cfg = load_config(args.config)

    if args.command == "run":
        from fundaudit.pipeline import run_pipeline

        result = run_pipeline(cfg, offline=args.offline)
        headline = result.headline
        if args.json:
            print(json.dumps(headline, indent=2, default=str))
        else:
            print_headline(headline)
            if result.validation_summary:
                print(f"Independent re-perform. : {result.validation_summary}")
            print("\nDeliverables:")
            for name, path in result.outputs.items():
                print(f"  {name:<14} {path}")
        structural_failures = headline["controls_total"] - headline["controls_passed"]
        return 1 if structural_failures else 0

    if args.command == "fetch":
        from fundaudit.extract.statements import extract_annual_report
        from fundaudit.market.ecb import fetch_ecb_rates
        from fundaudit.market.yahoo import fetch_yahoo
        from fundaudit.reference.security_master import load_security_master
        from fundaudit.sources import ensure_annual_report

        ensure_annual_report(cfg, offline=False)
        extraction = extract_annual_report(cfg.annual_report.local_path, cfg.sub_fund)
        master = load_security_master(cfg.security_master)
        fetch_yahoo(cfg, sorted(master["yahoo_ticker"].unique()))
        currencies = set(extraction.holdings["currency"]) | set(
            extraction.fx_rates["quote_currency"]
        )
        fetch_ecb_rates(cfg, sorted(currencies))
        from fundaudit.market.alt_evidence import fetch_alt_evidence

        fetch_alt_evidence(cfg, offline=False)
        print(f"Sources cached under {cfg.raw_market_dir.parent}")
        return 0

    if args.command == "extract":
        from fundaudit.extract.statements import extract_annual_report
        from fundaudit.sources import ensure_annual_report

        ensure_annual_report(cfg, offline=True)
        extraction = extract_annual_report(cfg.annual_report.local_path, cfg.sub_fund)
        cfg.processed_dir.mkdir(parents=True, exist_ok=True)
        for name, df in extraction.tables().items():
            df.to_csv(cfg.processed_dir / f"{name}.csv", index=False)
            print(f"{name:<24} {len(df):>4} rows")
        return 0

    if args.command == "validate":
        from fundaudit.reporting.validation_report import write_validation_report
        from fundaudit.validation.reperform import ValidationInputs, run_validation, summarise

        output_dir = args.output_dir or cfg.output_dir
        if not (output_dir / "run_manifest.json").exists():
            print(
                f"No run found in {output_dir}: run `fundaudit run --offline` first.",
                file=sys.stderr,
            )
            return 2
        manifest = json.loads((output_dir / "run_manifest.json").read_text(encoding="utf-8"))
        inputs = ValidationInputs.from_files(cfg, output_dir=output_dir)
        missing = inputs.missing_market_data()
        if missing:
            # Never report a re-performance on absent evidence, and never overwrite the published one.
            print(
                f"Raw market data for this run is not cached in {cfg.raw_market_dir}: {', '.join(missing)}.\n"
                "Yahoo Finance data is third-party content and is not committed to the repository.\n"
                "Run `fundaudit fetch` first, then `fundaudit validate`. The published re-performance in\n"
                f"{output_dir / 'independent_validation.md'} was left unchanged.",
                file=sys.stderr,
            )
            return 2
        df = run_validation(inputs)
        paths = write_validation_report(cfg, df, output_dir, manifest.get("run_id", "standalone"))
        summary = summarise(df)
        width = max(len(a) for a in df["area"])
        print("\n=== Independent re-performance (pure Python, no DuckDB) ===")
        for area, grp in df.groupby("area", sort=False):
            counts = ", ".join(f"{k} {v}" for k, v in grp["status"].value_counts().items())
            print(f"{area:<{width}} : {counts}")
        for _, r in df[df["status"] != "PASS"].iterrows():
            print(f"  {r['check_id']} {r['status']}: {r['actual']}")
        print(f"Total: {summary}")
        for name, path in paths.items():
            print(f"  {name:<14} {path}")
        return 1 if summary.get("FAIL", 0) else 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
