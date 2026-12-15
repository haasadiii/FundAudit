"""Historical closing prices from Yahoo Finance (via ``yfinance``).

Design choices that matter for an audit re-performance:

* ``auto_adjust=False`` — the *Close* field is used, never *Adj Close*: a
  dividend-adjusted price is not the price at which the fund was valued.
* Yahoo's *Close* is retro-actively **split**-adjusted. History is therefore
  pulled up to the run date and every split after the valuation date is
  captured so the warehouse can reverse it (``v_price_selected``).
* The quote metadata (currency, exchange, long name) is kept to verify the
  ticker mapping (currency match, name match, GBp vs GBP units).
* Every fetch outcome is recorded — a ticker with no data is evidence of an
  open item, not something to drop silently.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from fundaudit.config import Config
from fundaudit.utils.files import read_json, sha256_file, write_json

log = logging.getLogger(__name__)

PRICES_CSV = "yahoo_prices.csv"
SPLITS_CSV = "yahoo_splits.csv"
META_CSV = "yahoo_metadata.csv"
MANIFEST = "yahoo.manifest.json"
PRICE_WINDOW_AFTER_DAYS = 5
META_FIELDS = {
    "currency": "quote_currency_source",
    "exchangeName": "exchange_code",
    "fullExchangeName": "exchange_name",
    "longName": "long_name",
    "shortName": "short_name",
    "instrumentType": "instrument_type",
    "exchangeTimezoneName": "exchange_timezone",
}


def _fetch_one(ticker: str, start: date, end: date, retries: int, pause: float):
    import yfinance as yf  # imported lazily so offline runs need no network stack

    last_error = None
    for attempt in range(1, retries + 1):
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(
                start=start.isoformat(), end=end.isoformat(), auto_adjust=False, actions=True
            )
            meta = dict(tk.history_metadata or {})
            if hist is None or hist.empty:
                return (
                    pd.DataFrame(),
                    meta,
                    "NO_DATA",
                    "Yahoo returned no rows for the requested window",
                )
            return hist, meta, "OK", None
        except Exception as exc:  # network / parsing errors are retried
            last_error = f"{type(exc).__name__}: {exc}"
            log.warning("Yahoo fetch %s attempt %d failed: %s", ticker, attempt, last_error)
            time.sleep(pause * attempt * 4)
    return pd.DataFrame(), {}, "ERROR", last_error


def _probe_availability(ticker: str) -> tuple[dict, date | None, date | None]:
    """For a ticker with no data in the window, record what history Yahoo holds.

    This turns "no data" into documentary evidence (e.g. history only starts
    after the valuation date, or ends at a delisting date).
    """
    import yfinance as yf

    try:
        tk = yf.Ticker(ticker)
        hist = tk.history(period="max", auto_adjust=False)
        meta = dict(tk.history_metadata or {})
        if hist is not None and not hist.empty:
            return meta, hist.index.min().date(), hist.index.max().date()
    except Exception as exc:  # pragma: no cover - network dependent
        log.info(
            "yfinance availability probe for %s failed (%s); querying chart endpoint", ticker, exc
        )

    # Fallback: Yahoo's public chart endpoint, read directly (yfinance can fail to
    # parse metadata for symbols whose history was truncated after a delisting).
    try:  # pragma: no cover - network dependent
        from curl_cffi import requests as cffi_requests

        response = cffi_requests.get(
            f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker}",
            params={"range": "max", "interval": "1d"},
            impersonate="chrome",
            timeout=30,
        )
        payload = response.json()["chart"]["result"][0]
        meta = payload.get("meta", {})
        stamps = payload.get("timestamp") or []
        if not stamps:
            return meta, None, None
        first = datetime.fromtimestamp(min(stamps), UTC).date()
        last = datetime.fromtimestamp(max(stamps), UTC).date()
        return meta, first, last
    except Exception as exc:  # pragma: no cover - network dependent
        log.warning("Availability probe for %s failed: %s", ticker, exc)
        return {}, None, None


def _as_date(value) -> date | None:
    """Normalise Yahoo 'firstTradeDate' (epoch int or datetime) to a date."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(int(value), UTC).date()
    if hasattr(value, "date"):
        return value.date()
    try:
        return pd.Timestamp(value).date()
    except (ValueError, TypeError):
        return None


def fetch_yahoo(
    cfg: Config, tickers: list[str], offline: bool = False, run_date: date | None = None
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    raw_dir = cfg.raw_market_dir
    paths = {name: raw_dir / name for name in (PRICES_CSV, SPLITS_CSV, META_CSV)}

    if offline:
        for p in paths.values():
            if not p.exists():
                raise FileNotFoundError(f"{p} missing — run online once to cache Yahoo data")
        prices = pd.read_csv(paths[PRICES_CSV])
        prices["price_date"] = pd.to_datetime(prices["price_date"]).dt.date
        splits = pd.read_csv(paths[SPLITS_CSV])  # may legitimately be header-only
        splits["split_date"] = pd.to_datetime(splits["split_date"]).dt.date
        meta = pd.read_csv(paths[META_CSV])
        provenance = read_json(raw_dir / MANIFEST) if (raw_dir / MANIFEST).exists() else {}
        provenance["mode"] = "offline-cache"
        return prices, splits, meta, provenance

    import yfinance as yf

    run_date = run_date or date.today()
    start = cfg.valuation_date - timedelta(days=cfg.yahoo_lookback_days)
    end = max(run_date, cfg.valuation_date) + timedelta(days=1)
    window_end = cfg.valuation_date + timedelta(days=PRICE_WINDOW_AFTER_DAYS)

    price_rows, split_rows, meta_rows = [], [], []
    retrieved_at = datetime.now(UTC).isoformat(timespec="seconds")
    for i, ticker in enumerate(sorted(set(tickers)), start=1):
        hist, meta, status, error = _fetch_one(
            ticker, start, end, cfg.yahoo_max_retries, cfg.yahoo_pause_seconds
        )
        if status == "OK":
            history_from, history_to = hist.index.min().date(), hist.index.max().date()
        else:
            probe_meta, history_from, history_to = _probe_availability(ticker)
            meta = meta or probe_meta
        log.info("[%d/%d] %s -> %s (%d rows)", i, len(set(tickers)), ticker, status, len(hist))
        meta_rows.append(
            {
                "ticker": ticker,
                "fetch_status": status,
                "fetch_error": error,
                "rows_returned": int(len(hist)),
                "history_from_date": history_from,
                "history_to_date": history_to,
                "retrieved_at_utc": retrieved_at,
                **{dst: meta.get(src) for src, dst in META_FIELDS.items()},
                "first_trade_date": _as_date(meta.get("firstTradeDate")),
            }
        )
        if not hist.empty:
            idx_dates = [ts.date() for ts in hist.index]
            for d, (_, row) in zip(idx_dates, hist.iterrows()):
                if start <= d <= window_end:
                    price_rows.append(
                        {
                            "ticker": ticker,
                            "price_date": d,
                            "open": row.get("Open"),
                            "high": row.get("High"),
                            "low": row.get("Low"),
                            "close": row.get("Close"),
                            "adj_close": row.get("Adj Close"),
                            "volume": row.get("Volume"),
                            "dividend": row.get("Dividends", 0.0),
                        }
                    )
                ratio = row.get("Stock Splits", 0.0) or 0.0
                if ratio and ratio != 0:
                    split_rows.append(
                        {"ticker": ticker, "split_date": d, "split_ratio": float(ratio)}
                    )
        time.sleep(cfg.yahoo_pause_seconds)

    prices = pd.DataFrame(
        price_rows,
        columns=[
            "ticker",
            "price_date",
            "open",
            "high",
            "low",
            "close",
            "adj_close",
            "volume",
            "dividend",
        ],
    )
    splits = pd.DataFrame(split_rows, columns=["ticker", "split_date", "split_ratio"])
    meta_df = pd.DataFrame(meta_rows)

    raw_dir.mkdir(parents=True, exist_ok=True)
    prices.to_csv(paths[PRICES_CSV], index=False)
    splits.to_csv(paths[SPLITS_CSV], index=False)
    meta_df.to_csv(paths[META_CSV], index=False)
    provenance = {
        "source": "Yahoo Finance via yfinance (unadjusted Close, split events to run date)",
        "yfinance_version": getattr(yf, "__version__", "unknown"),
        "retrieved_at_utc": retrieved_at,
        "history_window": [start.isoformat(), end.isoformat()],
        "stored_price_window": [start.isoformat(), window_end.isoformat()],
        "tickers_requested": len(set(tickers)),
        "tickers_ok": int((meta_df["fetch_status"] == "OK").sum()),
        "sha256": {name: sha256_file(p) for name, p in paths.items()},
        "mode": "live",
    }
    write_json(raw_dir / MANIFEST, provenance)
    return prices, splits, meta_df, provenance
