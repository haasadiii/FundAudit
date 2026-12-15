"""Secondary price evidence for holdings without a primary-source close.

Why this exists
---------------
Yahoo Finance (the primary, automated price source) purges the history of a
security once it is delisted. Beazley plc was acquired by Zurich and its shares
were cancelled from trading on 02-Oct-2026, so no 30-Jun-2026 close can be
obtained from the primary source. Two independent, re-performable evidence
streams are gathered instead:

1. **Secondary end-of-day vendor** — LiveCharts (www.livecharts.co.uk) daily
   OHLCV history. Before it is relied on, the vendor is *reliability-tested*:
   its 30-Jun-2026 closes for every other LSE holding are compared with the
   primary source (``v_secondary_reliability``).
2. **Regulatory dealing disclosures** — Takeover Code Forms 8.3 / 8.5 / 8 (DD)
   published via RNS (mirrored by Investegate) on the business day after the
   valuation date. They report actual traded prices on 30-Jun-2026 and bound
   the possible valuation error.

Neither stream is the LSE *official* closing price from a licensed vendor, so
the item stays on the open-items log (severity driven by the bounded error)
until it is confirmed on Bloomberg / LSEG (see docs/beazley_price_investigation.md).

Every page fetched is cached verbatim with its SHA-256, so an offline run
re-performs the procedure on exactly the same evidence.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from fundaudit.config import Config
from fundaudit.market.form8 import classify_form, parse_disclosure_html, parse_listing_date
from fundaudit.utils.files import read_json, sha256_bytes, sha256_file, write_json
from fundaudit.utils.http import make_session

log = logging.getLogger(__name__)

PRICES_CSV = "secondary_prices.csv"
SOURCES_CSV = "secondary_sources.csv"
INDEX_CSV = "dealing_disclosures_index.csv"
DEALINGS_CSV = "dealing_disclosures.csv"
MANIFEST = "alt_evidence.manifest.json"

PRICE_COLUMNS = [
    "source",
    "symbol",
    "yahoo_ticker",
    "price_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "quote_unit",
    "carry_forward_flag",
    "url",
    "page_sha256",
    "retrieved_at_utc",
]
SOURCE_COLUMNS = ["yahoo_ticker", "symbol", "role", "status", "pages_fetched", "url"]
INDEX_COLUMNS = [
    "announcement_id",
    "currency",
    "pdf_description",
    "url",
    "title",
    "published_date",
    "form_type",
    "discloser",
    "dealing_date",
    "disclosure_date",
    "dealings_parsed",
    "included",
    "exclusion_reason",
    "page_sha256",
]
DEALING_COLUMNS = [
    "announcement_id",
    "currency",
    "pdf_description",
    "form_type",
    "discloser",
    "dealing_date",
    "side",
    "quantity",
    "price_high",
    "price_low",
    "price_unit",
    "raw",
]
TARGET_COLUMNS = [
    "currency",
    "pdf_description",
    "yahoo_ticker",
    "livecharts_symbol",
    "role",
    "investegate_tidm",
    "investegate_hint_page",
    "note",
]

LC_ROW_RE = re.compile(
    r"(\d{2}/\d{2}/\d{4})\s*</td>\s*" + r"\s*".join([r"<td[^>]*>\s*([\d,\.]+)\s*</td>"] * 5)
)
LISTING_ROW_RE = re.compile(
    r"(\d{1,2} \w{3} \d{4})(?:(?!\d{1,2} \w{3} \d{4}).)*?"
    r'href="(https://www\.investegate\.co\.uk/announcement/[^"]+/(\d+))"[^>]*>(.*?)</a>',
    re.S,
)


# ---------------------------------------------------------------------------
# configuration helpers
# ---------------------------------------------------------------------------
def settings(cfg: Config) -> dict:
    s = dict(cfg.raw.get("source", {}).get("alt_evidence", {}))
    s.setdefault("enabled", True)
    s.setdefault(
        "livecharts_url",
        "https://www.livecharts.co.uk/share_prices/historic-data-{symbol}-start-{offset}",
    )
    s.setdefault("livecharts_page_size", 30)
    s.setdefault("livecharts_max_offset", 300)
    s.setdefault(
        "investegate_listing_url", "https://www.investegate.co.uk/company/{tidm}?page={page}"
    )
    s.setdefault("disclosure_publication_days", 3)
    s.setdefault("request_pause_seconds", 0.7)
    s.setdefault("window_before_days", 10)
    s.setdefault("window_after_days", 5)
    return s


def evidence_dir(cfg: Config) -> Path:
    return cfg.raw_market_dir.parent / "evidence"


def targets_path(cfg: Config) -> Path:
    rel = cfg.raw.get("paths", {}).get(
        "alt_evidence_targets", "data/reference/alt_evidence_targets.csv"
    )
    path = Path(rel)
    return path if path.is_absolute() else cfg.root / path


def load_targets(cfg: Config) -> pd.DataFrame:
    path = targets_path(cfg)
    if not path.exists():
        return pd.DataFrame(columns=TARGET_COLUMNS)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = set(TARGET_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"{path} missing columns {sorted(missing)}")
    bad_role = ~df["role"].isin(["TARGET", "RELIABILITY_SAMPLE"])
    if bad_role.any():
        raise ValueError(f"unknown role(s) in {path}: {df.loc[bad_role, 'role'].unique().tolist()}")
    df["investegate_hint_page"] = pd.to_numeric(
        df["investegate_hint_page"].replace("", None), errors="coerce"
    )
    df["note"] = df["note"].replace("", None)
    return df[TARGET_COLUMNS]


def livecharts_symbol(yahoo_ticker: str) -> str:
    """LSE TIDMs shorter than three characters carry a trailing dot (RR., NG.)."""
    tidm = yahoo_ticker.removesuffix(".L")
    return tidm if len(tidm) >= 3 else tidm + "."


# ---------------------------------------------------------------------------
# parsers (pure functions, unit-tested)
# ---------------------------------------------------------------------------
def parse_livecharts_history(raw_html: str) -> list[dict]:
    rows = []
    for d, o, h, low, c, v in LC_ROW_RE.findall(raw_html):

        def num(x: str) -> float:
            return float(x.replace(",", ""))

        rows.append(
            {
                "price_date": datetime.strptime(d, "%d/%m/%Y").date(),
                "open": num(o),
                "high": num(h),
                "low": num(low),
                "close": num(c),
                "volume": num(v),
            }
        )
    return rows


def flag_carry_forward(rows: list[dict]) -> list[dict]:
    """Flag rows that repeat the previous trading day's OHLCV exactly.

    A vendor that rolls the last values forward on a non-trading day (e.g. the
    suspension day of a delisted share) produces such rows; they are not
    observations of trading on that date.
    """
    ordered = sorted(rows, key=lambda r: r["price_date"])
    prev = None
    for r in ordered:
        key = (r["open"], r["high"], r["low"], r["close"], r["volume"])
        r["carry_forward_flag"] = prev is not None and key == prev
        prev = key
    return ordered


def parse_investegate_listing(raw_html: str) -> list[dict]:
    out = []
    for d, url, ann_id, title in LISTING_ROW_RE.findall(raw_html):
        published = parse_listing_date(d)
        clean = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", title)).strip()
        if published and "/announcement/" in url:
            out.append(
                {"published_date": published, "url": url, "announcement_id": ann_id, "title": clean}
            )
    return out


# ---------------------------------------------------------------------------
# fetch (live) / load (offline)
# ---------------------------------------------------------------------------
def _empty_frames() -> dict[str, pd.DataFrame]:
    return {
        "prices": pd.DataFrame(columns=PRICE_COLUMNS),
        "sources": pd.DataFrame(columns=SOURCE_COLUMNS),
        "index": pd.DataFrame(columns=INDEX_COLUMNS),
        "dealings": pd.DataFrame(columns=DEALING_COLUMNS),
    }


def _read_cached(folder: Path) -> dict[str, pd.DataFrame]:
    frames = {
        "prices": pd.read_csv(folder / PRICES_CSV),
        "sources": pd.read_csv(folder / SOURCES_CSV),
        "index": pd.read_csv(folder / INDEX_CSV),
        "dealings": pd.read_csv(folder / DEALINGS_CSV),
    }
    return frames


def _get(session, url: str, cache: Path, pause: float, offline: bool) -> bytes | None:
    if cache.exists() and offline:
        return cache.read_bytes()
    if offline:
        return None
    response = session.get(url, timeout=45)
    time.sleep(pause)
    if response.status_code != 200 or not response.content:
        log.warning("GET %s -> HTTP %s", url, response.status_code)
        return None
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(response.content)
    return response.content


def _fetch_livecharts(cfg, s, session, targets, folder, retrieved_at):
    vd = cfg.valuation_date
    lo, hi = (
        vd - timedelta(days=int(s["window_before_days"])),
        vd + timedelta(days=int(s["window_after_days"])),
    )
    price_rows, source_rows = [], []
    for _, t in targets.iterrows():
        symbol = t["livecharts_symbol"] or livecharts_symbol(t["yahoo_ticker"])
        collected: dict[date, dict] = {}
        status, pages, last_url = "NOT_FOUND", 0, None
        for offset in range(0, int(s["livecharts_max_offset"]) + 1, int(s["livecharts_page_size"])):
            url = s["livecharts_url"].format(symbol=symbol, offset=offset)
            content = _get(
                session,
                url,
                folder / "livecharts" / f"{symbol}_start-{offset}.html",
                float(s["request_pause_seconds"]),
                offline=False,
            )
            pages += 1
            last_url = url
            if content is None:
                status = "HTTP_ERROR"
                break
            rows = parse_livecharts_history(content.decode("utf-8", errors="replace"))
            if not rows:
                status = "NO_HISTORY" if offset == 0 else status
                break
            digest = sha256_bytes(content)
            for r in rows:
                if lo <= r["price_date"] <= hi:
                    collected[r["price_date"]] = {**r, "url": url, "page_sha256": digest}
            if min(r["price_date"] for r in rows) <= lo:
                break
        if vd in collected:
            status = "FOUND"
        for r in flag_carry_forward(list(collected.values())):
            price_rows.append(
                {
                    "source": "LiveCharts",
                    "symbol": symbol,
                    "yahoo_ticker": t["yahoo_ticker"],
                    **r,
                    "quote_unit": "GBp",
                    "retrieved_at_utc": retrieved_at,
                }
            )
        source_rows.append(
            {
                "yahoo_ticker": t["yahoo_ticker"],
                "symbol": symbol,
                "role": t["role"],
                "status": status,
                "pages_fetched": pages,
                "url": last_url,
            }
        )
        log.info("LiveCharts %-6s %-18s -> %s", symbol, t["role"], status)
    return pd.DataFrame(price_rows, columns=PRICE_COLUMNS), pd.DataFrame(
        source_rows, columns=SOURCE_COLUMNS
    )


def _listing_pages(cfg, s, session, tidm, hint, folder, window):
    """Walk the Investegate company listing from ``hint`` to cover the window."""
    lo, hi = window
    seen: dict[int, list[dict]] = {}

    def page(n: int) -> list[dict]:
        if n not in seen:
            url = s["investegate_listing_url"].format(tidm=tidm, page=n)
            content = _get(
                session,
                url,
                folder / "rns" / f"listing_{tidm}_p{n}.html",
                float(s["request_pause_seconds"]),
                offline=False,
            )
            seen[n] = (
                parse_investegate_listing(content.decode("utf-8", errors="replace"))
                if content
                else []
            )
        return seen[n]

    n = int(hint) if hint and hint > 0 else 1
    for _ in range(60):  # newest first: higher page number = older announcements
        entries = page(n)
        if not entries:
            break
        newest, oldest = (
            max(e["published_date"] for e in entries),
            min(e["published_date"] for e in entries),
        )
        if oldest > hi:
            n += 1
        elif newest < lo and n > 1:
            n -= 1
        else:
            break
    # extend to neighbouring pages while they still overlap the window
    k = n
    while k > 1 and page(k - 1) and min(e["published_date"] for e in page(k - 1)) <= hi:
        k -= 1
    k = n
    while page(k + 1) and max(e["published_date"] for e in page(k + 1)) >= lo:
        k += 1
    return [e for entries in seen.values() for e in entries if lo <= e["published_date"] <= hi]


def _fetch_disclosures(cfg, s, session, targets, folder):
    vd = cfg.valuation_date
    window = (vd + timedelta(days=1), vd + timedelta(days=int(s["disclosure_publication_days"])))
    index_rows, dealing_rows = [], []
    for _, t in targets[
        (targets["role"] == "TARGET") & (targets["investegate_tidm"] != "")
    ].iterrows():
        entries = _listing_pages(
            cfg, s, session, t["investegate_tidm"], t["investegate_hint_page"], folder, window
        )
        unique = {e["announcement_id"]: e for e in entries}
        log.info(
            "Investegate %s: %d announcements published %s..%s",
            t["investegate_tidm"],
            len(unique),
            *window,
        )
        for ann_id, e in sorted(unique.items()):
            form = classify_form(e["title"])
            if form is None:
                continue
            content = _get(
                session,
                e["url"],
                folder / "rns" / f"{ann_id}.html",
                float(s["request_pause_seconds"]),
                offline=False,
            )
            if content is None:
                index_rows.append(
                    {
                        "announcement_id": ann_id,
                        "currency": t["currency"],
                        "pdf_description": t["pdf_description"],
                        "url": e["url"],
                        "title": e["title"],
                        "published_date": e["published_date"],
                        "form_type": form,
                        "included": False,
                        "exclusion_reason": "fetch failed",
                        "dealings_parsed": 0,
                    }
                )
                continue
            d = parse_disclosure_html(content.decode("utf-8", errors="replace"))
            included = d.dealing_date == vd and bool(d.dealings)
            if d.dealing_date != vd:
                reason = (
                    f"dealing date {d.dealing_date}"
                    if d.dealing_date
                    else "dealing date not stated"
                )
            elif not d.dealings:
                reason = "no share dealings (derivatives / positions only)"
            else:
                reason = None
            index_rows.append(
                {
                    "announcement_id": ann_id,
                    "currency": t["currency"],
                    "pdf_description": t["pdf_description"],
                    "url": e["url"],
                    "title": e["title"],
                    "published_date": e["published_date"],
                    "form_type": form,
                    "discloser": d.discloser,
                    "dealing_date": d.dealing_date,
                    "disclosure_date": d.disclosure_date,
                    "dealings_parsed": len(d.dealings),
                    "included": included,
                    "exclusion_reason": reason,
                    "page_sha256": sha256_bytes(content),
                }
            )
            if included:
                for row in d.dealings:
                    dealing_rows.append(
                        {
                            "announcement_id": ann_id,
                            "currency": t["currency"],
                            "pdf_description": t["pdf_description"],
                            "form_type": form,
                            "discloser": d.discloser,
                            "dealing_date": d.dealing_date,
                            "side": row.side,
                            "quantity": float(row.quantity) if row.quantity is not None else None,
                            "price_high": float(row.price_high),
                            "price_low": float(row.price_low),
                            "price_unit": row.price_unit,
                            "raw": row.raw[:200],
                        }
                    )
    return pd.DataFrame(index_rows, columns=INDEX_COLUMNS), pd.DataFrame(
        dealing_rows, columns=DEALING_COLUMNS
    )


def fetch_alt_evidence(cfg: Config, offline: bool = False) -> tuple[dict[str, pd.DataFrame], dict]:
    """Return evidence frames (prices, sources, index, dealings) and provenance."""
    s = settings(cfg)
    folder = evidence_dir(cfg)
    targets = load_targets(cfg)
    if not s["enabled"] or targets.empty:
        return _empty_frames(), {"mode": "disabled"}

    if offline:
        if not all(
            (folder / f).exists() for f in (PRICES_CSV, SOURCES_CSV, INDEX_CSV, DEALINGS_CSV)
        ):
            log.warning(
                "Secondary price evidence not cached in %s — run `fundaudit fetch` online", folder
            )
            return _empty_frames(), {"mode": "not-cached"}
        provenance = read_json(folder / MANIFEST) if (folder / MANIFEST).exists() else {}
        provenance["mode"] = "offline-cache"
        return _read_cached(folder), provenance

    session = make_session()
    retrieved_at = datetime.now(UTC).isoformat(timespec="seconds")
    prices, sources = _fetch_livecharts(cfg, s, session, targets, folder, retrieved_at)
    index, dealings = _fetch_disclosures(cfg, s, session, targets, folder)

    folder.mkdir(parents=True, exist_ok=True)
    paths = {PRICES_CSV: prices, SOURCES_CSV: sources, INDEX_CSV: index, DEALINGS_CSV: dealings}
    for name, df in paths.items():
        df.to_csv(folder / name, index=False)
    provenance = {
        "source": "LiveCharts end-of-day history; Takeover Code Form 8 disclosures (RNS via Investegate)",
        "retrieved_at_utc": retrieved_at,
        "targets": targets.loc[targets["role"] == "TARGET", "pdf_description"].tolist(),
        "reliability_sample": int((targets["role"] == "RELIABILITY_SAMPLE").sum()),
        "disclosures_indexed": int(len(index)),
        "disclosures_included": int(index["included"].astype(bool).sum()) if not index.empty else 0,
        "sha256": {name: sha256_file(folder / name) for name in paths},
        "mode": "live",
    }
    write_json(folder / MANIFEST, provenance)
    return _read_cached(folder), provenance


def typed_frames(frames: dict[str, pd.DataFrame], targets: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Warehouse tables with explicit types (also for empty frames)."""
    prices = frames["prices"].copy()
    prices["price_date"] = pd.to_datetime(prices["price_date"]).dt.date
    for col in ("open", "high", "low", "close", "volume"):
        prices[col] = pd.to_numeric(prices[col], errors="coerce").astype("float64")
    prices["carry_forward_flag"] = prices["carry_forward_flag"].astype("boolean")
    for col in (
        "source",
        "symbol",
        "yahoo_ticker",
        "quote_unit",
        "url",
        "page_sha256",
        "retrieved_at_utc",
    ):
        prices[col] = prices[col].astype("string")

    sources = frames["sources"].copy()
    for col in ("yahoo_ticker", "symbol", "role", "status", "url"):
        sources[col] = sources[col].astype("string")
    sources["pages_fetched"] = pd.to_numeric(sources["pages_fetched"], errors="coerce").astype(
        "Int64"
    )

    index = frames["index"].copy()
    for col in ("published_date", "dealing_date", "disclosure_date"):
        index[col] = pd.to_datetime(index[col]).dt.date
    index["included"] = index["included"].astype("boolean")
    index["dealings_parsed"] = pd.to_numeric(index["dealings_parsed"], errors="coerce").astype(
        "Int64"
    )
    for col in (
        "announcement_id",
        "currency",
        "pdf_description",
        "url",
        "title",
        "form_type",
        "discloser",
        "exclusion_reason",
        "page_sha256",
    ):
        index[col] = index[col].astype("string")

    dealings = frames["dealings"].copy()
    dealings["dealing_date"] = pd.to_datetime(dealings["dealing_date"]).dt.date
    for col in ("quantity", "price_high", "price_low"):
        dealings[col] = pd.to_numeric(dealings[col], errors="coerce").astype("float64")
    for col in (
        "announcement_id",
        "currency",
        "pdf_description",
        "form_type",
        "discloser",
        "side",
        "price_unit",
        "raw",
    ):
        dealings[col] = dealings[col].astype("string")

    tgt = targets.copy()
    for col in (
        "currency",
        "pdf_description",
        "yahoo_ticker",
        "livecharts_symbol",
        "role",
        "investegate_tidm",
        "note",
    ):
        tgt[col] = tgt[col].astype("string")
    tgt["investegate_hint_page"] = pd.to_numeric(
        tgt["investegate_hint_page"], errors="coerce"
    ).astype("Int64")
    return {
        "mkt_secondary_prices": prices,
        "mkt_secondary_sources": sources,
        "mkt_dealing_disclosures_index": index,
        "mkt_dealing_disclosures": dealings,
        "ref_alt_evidence_targets": tgt,
    }
