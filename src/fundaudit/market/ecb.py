"""ECB euro foreign-exchange reference rates via the ECB Data Portal API.

Series key: ``EXR.D.<CCY>.EUR.SP00.A`` — daily reference rate, quoted as units
of foreign currency per 1 EUR (the same convention as the fund's note 2 k)).
Rates are published around 16:00 CET for the 14:15 CET concertation.

The raw CSV response is stored unchanged together with a provenance record
(URL, retrieval timestamp, SHA-256), so the test can be re-performed offline.
"""

from __future__ import annotations

import io
import logging
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from fundaudit.config import Config
from fundaudit.utils.files import read_json, sha256_bytes, write_json
from fundaudit.utils.http import make_session

log = logging.getLogger(__name__)

RAW_CSV = "ecb_exr.csv"
MANIFEST = "ecb_exr.manifest.json"


def build_url(base_url: str, currencies: list[str], start: date, end: date) -> tuple[str, dict]:
    key = f"D.{'+'.join(sorted(set(currencies)))}.EUR.SP00.A"
    params = {"startPeriod": start.isoformat(), "endPeriod": end.isoformat(), "format": "csvdata"}
    return f"{base_url.rstrip('/')}/{key}", params


def parse_ecb_csv(text: str) -> pd.DataFrame:
    """Parse an ECB SDMX 'csvdata' response into a tidy rate table."""
    raw = pd.read_csv(io.StringIO(text), dtype=str)
    required = {"KEY", "CURRENCY", "CURRENCY_DENOM", "TIME_PERIOD", "OBS_VALUE"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"ECB response missing columns: {sorted(missing)}")
    df = pd.DataFrame(
        {
            "series_key": raw["KEY"],
            "currency": raw["CURRENCY"],
            "denominator": raw["CURRENCY_DENOM"],
            "rate_date": pd.to_datetime(raw["TIME_PERIOD"]).dt.date,
            "rate": pd.to_numeric(raw["OBS_VALUE"], errors="coerce"),
            "obs_status": raw.get("OBS_STATUS"),
            "title": raw.get("TITLE"),
        }
    )
    df = df.dropna(subset=["rate"])
    if (df["denominator"] != "EUR").any():
        raise ValueError("Unexpected ECB denominator — expected EUR-based reference rates")
    return df.sort_values(["currency", "rate_date"]).reset_index(drop=True)


def fetch_ecb_rates(
    cfg: Config, currencies: list[str], offline: bool = False
) -> tuple[pd.DataFrame, dict]:
    raw_dir = cfg.raw_market_dir
    raw_path = raw_dir / RAW_CSV
    manifest_path = raw_dir / MANIFEST
    currencies = sorted({c for c in currencies if c != cfg.base_currency})

    if offline:
        if not raw_path.exists():
            raise FileNotFoundError(f"{raw_path} missing — run online once to cache ECB rates")
        text = raw_path.read_text(encoding="utf-8")
        provenance = read_json(manifest_path) if manifest_path.exists() else {}
        provenance["mode"] = "offline-cache"
    else:
        start = cfg.valuation_date - timedelta(days=cfg.ecb_lookback_days)
        end = cfg.valuation_date + timedelta(days=3)
        url, params = build_url(cfg.ecb_base_url, currencies, start, end)
        log.info("Fetching ECB reference rates %s %s", url, params)
        response = make_session().get(
            url, params=params, timeout=60, headers={"Accept": "text/csv"}
        )
        response.raise_for_status()
        text = response.text
        raw_dir.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(text, encoding="utf-8")
        provenance = {
            "source": "ECB Data Portal — EXR euro foreign exchange reference rates",
            "url": response.url,
            "currencies": currencies,
            "retrieved_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "sha256": sha256_bytes(text.encode("utf-8")),
            "http_status": response.status_code,
            "mode": "live",
        }
        write_json(manifest_path, provenance)

    df = parse_ecb_csv(text)
    missing = set(currencies) - set(df["currency"])
    if missing:
        log.warning("ECB returned no rates for: %s", sorted(missing))
    provenance["rows"] = int(len(df))
    return df, provenance
