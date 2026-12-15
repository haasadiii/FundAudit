"""Independent re-performance of the FundAudit methodology — without DuckDB.

The production procedures are SQL views in a DuckDB warehouse. This module
re-performs every key calculation a second time, in plain Python (``decimal``
for money, ``pandas`` for tables), from the raw inputs on disk, and reconciles
the result to the SQL output. Nothing here imports the SQL layer or reuses
its helpers (the ISIN check digit, name matching, price selection and FX
logic are re-implemented), so an error in one implementation shows up as a
reconciliation difference rather than being reproduced.

It also runs in environments where DuckDB is unavailable: everything it
needs is a CSV/JSON file in ``data/`` and ``output/``.

Each check documents an objective, the procedure performed, the expected and
actual result and a status:

    PASS     re-performed result agrees / assertion holds
    FAIL     disagreement or assertion violated (needs follow-up)
    WARN     holds with a caveat that a reviewer should read
    INFO     informational evidence (no pass/fail criterion)
    NOT_RUN  input not available (e.g. raw market data not cached)
"""

from __future__ import annotations

import difflib
import json
import math
import re
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from fundaudit.config import Config

# Yahoo Finance exchange code expected for each ISO 10383 MIC used in the master.
MIC_TO_YAHOO = {
    "XLON": "LSE",
    "XPAR": "PAR",
    "XETR": "GER",
    "XSWX": "EBS",
    "XVTX": "EBS",
    "XMAD": "MCE",
    "XAMS": "AMS",
    "XBRU": "BRU",
    "XMIL": "MIL",
    "XCSE": "CPH",
    "XWBO": "VIE",
    "XSTO": "STO",
    "XHEL": "HEL",
    "XOSL": "OSL",
    "XLIS": "LIS",
    "XDUB": "ISE",
    "XNYS": "NYQ",
    "XNAS": "NMS",
}
LEGAL_FORMS = {
    "ag",
    "sa",
    "se",
    "nv",
    "plc",
    "spa",
    "s",
    "p",
    "a",
    "ab",
    "as",
    "asa",
    "oyj",
    "inc",
    "ltd",
    "group",
    "holding",
    "holdings",
    "the",
    "co",
    "cie",
    "et",
    "de",
    "reg",
    "regd",
    "shs",
    "ord",
    "class",
    "corp",
    "corporation",
    "company",
    "limited",
    "aktiengesellschaft",
    "societe",
    "anonyme",
    "compagnie",
    "kgaa",
    "vz",
    "pref",
    "bearer",
    "namen",
    "akt",
    "partizsch",
    "partizipationsschein",
    "l",
    "en",
    "commandite",
    "par",
    "actions",
}

ZERO = Decimal("0")
# Common abbreviations in fund reports and vendor names, expanded before matching.
ABBREVIATIONS = {
    "intl": "international",
    "hldgs": "holdings",
    "grp": "group",
    "svcs": "services",
    "tech": "technologies",
    "mfg": "manufacturing",
    "ind": "industries",
    "inds": "industries",
}


def D(value: Any) -> Decimal | None:
    if value is None or (isinstance(value, float) and math.isnan(value)) or value == "":
        return None
    return Decimal(str(value).replace(",", ""))


# ---------------------------------------------------------------------------
# result container
# ---------------------------------------------------------------------------
@dataclass
class Check:
    check_id: str
    area: str
    objective: str
    procedure: str
    expected: str
    actual: str
    status: str
    difference: float | None = None
    detail: str = ""


@dataclass
class ValidationInputs:
    cfg: Config
    processed: dict[str, pd.DataFrame]
    master: pd.DataFrame
    alt_targets: pd.DataFrame
    manual_evidence: pd.DataFrame
    corporate_events: pd.DataFrame
    yahoo_prices: pd.DataFrame | None
    yahoo_splits: pd.DataFrame | None
    yahoo_meta: pd.DataFrame | None
    ecb: pd.DataFrame | None
    secondary_prices: pd.DataFrame | None
    dealings: pd.DataFrame | None
    sql_valuation: pd.DataFrame
    sql_alt: pd.DataFrame | None
    sql_headline: dict
    pdf_path: Path | None = None
    notes: list[str] = field(default_factory=list)

    # Raw market files that every price-, FX- and mapping-related check relies on.
    REQUIRED_MARKET_FILES = (
        "yahoo_prices.csv",
        "yahoo_splits.csv",
        "yahoo_metadata.csv",
        "ecb_exr.csv",
    )

    def missing_market_data(self) -> list[str]:
        """Required raw market files that are not cached on disk.

        Without them the price-dependent checks would compare against nothing and could
        pass vacuously, so a re-performance should not be run (or reported) at all.
        """
        loaded = {
            "yahoo_prices.csv": self.yahoo_prices,
            "yahoo_splits.csv": self.yahoo_splits,
            "yahoo_metadata.csv": self.yahoo_meta,
            "ecb_exr.csv": self.ecb,
        }
        return [name for name in self.REQUIRED_MARKET_FILES if loaded[name] is None]

    # -- constructors ---------------------------------------------------------
    @staticmethod
    def _read_optional(path: Path, **kw) -> pd.DataFrame | None:
        return pd.read_csv(path, **kw) if path.exists() else None

    @classmethod
    def _read_or_empty(cls, path: Path) -> pd.DataFrame:
        df = cls._read_optional(path, dtype=str, keep_default_na=False)
        return df if df is not None else pd.DataFrame()

    @classmethod
    def _common(cls, cfg: Config, processed_dir: Path | None) -> dict:
        processed_dir = Path(processed_dir or cfg.processed_dir)
        processed = {
            p.stem: pd.read_csv(p, dtype=str, keep_default_na=False)
            for p in sorted(processed_dir.glob("pdf_*.csv"))
        }
        raw = cfg.raw_market_dir
        evidence = raw.parent / "evidence"
        ref = cfg.security_master.parent
        return {
            "cfg": cfg,
            "processed": processed,
            "master": pd.read_csv(cfg.security_master, dtype=str, keep_default_na=False),
            "alt_targets": cls._read_or_empty(ref / "alt_evidence_targets.csv"),
            "manual_evidence": cls._read_or_empty(cfg.manual_evidence),
            "corporate_events": cls._read_or_empty(ref / "corporate_events.csv"),
            "yahoo_prices": cls._read_optional(raw / "yahoo_prices.csv"),
            "yahoo_splits": cls._read_optional(raw / "yahoo_splits.csv"),
            "yahoo_meta": cls._read_optional(raw / "yahoo_metadata.csv"),
            "ecb": cls._read_optional(raw / "ecb_exr.csv", dtype=str),
            "secondary_prices": cls._read_optional(evidence / "secondary_prices.csv"),
            "dealings": cls._read_optional(evidence / "dealing_disclosures.csv"),
            "pdf_path": cfg.annual_report.local_path
            if cfg.annual_report.local_path.exists()
            else None,
        }

    @classmethod
    def from_files(
        cls, cfg: Config, output_dir: Path | None = None, processed_dir: Path | None = None
    ) -> ValidationInputs:
        """Load SQL results from the deliverables written by a pipeline run."""
        out = Path(output_dir or cfg.output_dir)
        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        return cls(
            **cls._common(cfg, processed_dir),
            sql_valuation=pd.read_csv(out / "independent_valuation.csv"),
            sql_alt=cls._read_optional(out / "price_evidence.csv"),
            sql_headline=manifest["headline"],
        )

    @classmethod
    def from_results(
        cls, cfg: Config, results, processed_dir: Path | None = None
    ) -> ValidationInputs:
        """Use the SQL results of the current run (in memory)."""
        return cls(
            **cls._common(cfg, processed_dir),
            sql_valuation=results["valuation"],
            sql_alt=results.frames.get("alt_evidence"),
            sql_headline=results.headline(),
        )


# ---------------------------------------------------------------------------
# independent re-implementations
# ---------------------------------------------------------------------------
def isin_valid(isin: str) -> bool:
    """ISO 6166 check digit (Luhn over the letter-expanded digit string)."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin or ""):
        return False
    digits = "".join(str(int(ch, 36)) for ch in isin[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            n = n - 9 if n > 9 else n
        total += n
    return (10 - total % 10) % 10 == int(isin[-1])


def normalise_name(name: str) -> list[str]:
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    text = text.replace("&", " and ").replace(".", "")
    tokens = [ABBREVIATIONS.get(t, t) for t in re.findall(r"[a-z0-9]+", text)]
    return [t for t in tokens if t not in LEGAL_FORMS]


def name_match(a: str, b: str) -> tuple[float, bool]:
    ta, tb = normalise_name(a), normalise_name(b)
    ratio = difflib.SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    shorter, longer = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    contained = bool(shorter) and all(
        any(s == l or l.startswith(s) or s.startswith(l) for l in longer) for s in shorter
    )
    return ratio, contained


def rel_status(rd: float | None, agree: float, exception: float) -> str:
    if rd is None or (isinstance(rd, float) and math.isnan(rd)):
        return "NOT_VERIFIED"
    if abs(rd) <= agree:
        return "AGREED"
    if abs(rd) <= exception:
        return "WITHIN_TOLERANCE"
    return "EXCEPTION"


def _status(ok: bool, warn: bool = False) -> str:
    return "PASS" if ok and not warn else ("WARN" if ok else "FAIL")


def _fmt(x: Any, nd: int = 2) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    if isinstance(x, (int, float, Decimal)):
        return f"{float(x):,.{nd}f}"
    return str(x)


# ---------------------------------------------------------------------------
# re-performance engine
# ---------------------------------------------------------------------------
class Reperformer:
    def __init__(self, inp: ValidationInputs):
        self.inp = inp
        self.cfg = inp.cfg
        self.vd = inp.cfg.valuation_date
        self.tol = inp.cfg.tolerances
        self.checks: list[Check] = []
        p = inp.processed
        self.h = p["pdf_holdings"].copy()
        self.h["q"] = self.h["quantity"].map(D)
        self.h["mv"] = self.h["market_value_eur"].map(D)
        self.h["cost"] = self.h["cost_eur"].map(D)
        fx = p["pdf_fx_rates"]
        self.fund_fx = {
            r.quote_currency: D(r.rate)
            for r in fx[fx["base_currency"] == inp.cfg.base_currency].itertuples()
        }
        self.fund_fx[inp.cfg.base_currency] = Decimal(1)
        m = inp.master.copy()
        self.master = m.set_index(["currency", "pdf_description"])
        self.reval = self._revalue()

    def add(self, *args, **kw) -> None:
        self.checks.append(Check(*args, **kw))

    # -- market data selection (independent of v_price_selected / v_fx_selected) --
    def _selected_prices(self) -> dict[str, dict]:
        y = self.inp.yahoo_prices
        if y is None:
            return {}
        y = y.copy()
        y["price_date"] = pd.to_datetime(y["price_date"]).dt.date
        y = y[(y["price_date"] <= self.vd) & y["close"].notna()]
        sel = y.sort_values("price_date").groupby("ticker").tail(1).set_index("ticker")
        factors: dict[str, float] = {}
        s = self.inp.yahoo_splits
        if s is not None and not s.empty:
            s = s.copy()
            s["split_date"] = pd.to_datetime(s["split_date"]).dt.date
            for r in s[s["split_date"] > self.vd].itertuples():
                factors[r.ticker] = factors.get(r.ticker, 1.0) * float(r.split_ratio)
        return {
            t: {
                "date": r.price_date,
                "close": float(r.close),
                "adj_close": float(r.adj_close) if pd.notna(r.adj_close) else None,
                "volume": r.volume,
                "split_factor": factors.get(t, 1.0),
            }
            for t, r in sel.iterrows()
        }

    def _selected_ecb(self) -> dict[str, tuple[date, Decimal]]:
        e = self.inp.ecb
        if e is None:
            return {}
        e = e.copy()
        e["d"] = pd.to_datetime(e["TIME_PERIOD"]).dt.date
        e = e[(e["d"] <= self.vd) & (e["OBS_VALUE"] != "")]
        sel = e.sort_values("d").groupby("CURRENCY").tail(1)
        out = {r.CURRENCY: (r.d, D(r.OBS_VALUE)) for r in sel.itertuples()}
        out[self.cfg.base_currency] = (self.vd, Decimal(1))
        return out

    def _revalue(self) -> pd.DataFrame:
        prices, ecb = self._selected_prices(), self._selected_ecb()
        self.prices_sel, self.ecb_sel = prices, ecb
        rows = []
        for r in self.h.itertuples():
            key = (r.currency, r.description)
            m = self.master.loc[key] if key in self.master.index else None
            ticker = m["yahoo_ticker"] if m is not None else None
            mult = Decimal(str(m["price_multiplier"])) if m is not None else None
            f = self.fund_fx.get(r.currency)
            implied = r.mv * f / r.q if f else None
            px = prices.get(ticker) if ticker else None
            e = ecb.get(r.currency, (None, None))[1]
            p_ind = (
                Decimal(str(px["close"])) * Decimal(str(px["split_factor"])) * mult if px else None
            )
            ind_mv = r.q * p_ind / e if p_ind is not None and e else None
            price_eff = r.q * p_ind / f - r.mv if p_ind is not None else None
            fx_eff = r.q * p_ind * (1 / e - 1 / f) if p_ind is not None and e else None
            rd = float(p_ind / implied - 1) if p_ind is not None and implied else None
            rows.append(
                {
                    "holding_id": r.holding_id,
                    "currency": r.currency,
                    "description": r.description,
                    "ticker": ticker,
                    "q": r.q,
                    "mv": r.mv,
                    "fund_fx": f,
                    "ecb": e,
                    "implied": implied,
                    "multiplier": mult,
                    "close_raw": px["close"] if px else None,
                    "adj_close_raw": px["adj_close"] if px else None,
                    "price_date": px["date"] if px else None,
                    "volume": px["volume"] if px else None,
                    "p_ind": p_ind,
                    "ind_mv": ind_mv,
                    "price_eff": price_eff,
                    "fx_eff": fx_eff,
                    "val_diff": (ind_mv - r.mv) if ind_mv is not None else None,
                    "rel_diff": rd,
                    "status": rel_status(
                        rd, self.tol["price_agree_rel"], self.tol["price_exception_rel"]
                    ),
                }
            )
        return pd.DataFrame(rows)

    # ------------------------------------------------------------------ checks
    def completeness(self) -> None:
        h, p, ct = self.h, self.inp.processed, self.cfg.control_totals
        keys = list(zip(h["currency"], h["description"]))
        in_master = [k in self.master.index for k in keys]
        dup_master = self.inp.master.duplicated(["currency", "pdf_description"]).sum()
        sql_n = len(self.inp.sql_valuation)
        self.add(
            "COMP-01",
            "Portfolio completeness",
            "Every extracted holding is mapped once and valued once",
            "Count PDF holdings, security-master matches (unique key currency+description) and SQL valuation rows",
            f"{len(h)} = {len(h)} = {len(h)}",
            f"{len(h)} holdings, {sum(in_master)} mapped, {sql_n} valued, {dup_master} duplicate master keys",
            _status(
                all(in_master)
                and sql_n == len(h)
                and dup_master == 0
                and len(set(keys)) == len(keys)
            ),
        )

        tot = p["pdf_portfolio_totals"].set_index("line_item")
        sum_mv, sum_cost = sum(h["mv"]), sum(h["cost"])
        printed_mv, printed_cost = (
            D(tot.loc["Total investments in securities", "market_value_eur"]),
            D(tot.loc["Total investments in securities", "cost_eur"]),
        )
        target_mv, target_cost = (
            Decimal(f"{ct['securities_market_value']:.2f}"),
            Decimal(f"{ct['securities_acquisition_cost']:.2f}"),
        )
        self.add(
            "COMP-02",
            "Portfolio completeness",
            "Holdings foot to the printed total and the independent control totals",
            "Decimal sum of 71 holding lines vs 'Total investments in securities' (p.24) and the engagement control totals",
            f"MV {_fmt(target_mv)} / cost {_fmt(target_cost)}",
            f"MV {_fmt(sum_mv)} (printed {_fmt(printed_mv)}) / cost {_fmt(sum_cost)} (printed {_fmt(printed_cost)})",
            _status(sum_mv == printed_mv == target_mv and sum_cost == printed_cost == target_cost),
            float(sum_mv - target_mv),
        )

        sub = p["pdf_currency_subtotals"]
        diffs = []
        for r in sub.itertuples():
            blk = h[h["currency"] == r.currency]
            diffs.append(
                (
                    r.currency,
                    sum(blk["mv"]) - D(r.market_value_eur),
                    sum(blk["cost"]) - D(r.cost_eur),
                    len(blk) == int(r.holdings_in_block),
                )
            )
        ok = all(dm == 0 and dc == 0 and n for _, dm, dc, n in diffs)
        self.add(
            "COMP-03",
            "Portfolio completeness",
            "Currency blocks foot to their printed subtotals",
            "Re-foot each currency block (MV, cost, line count) against its subtotal line",
            "all differences 0.00",
            "; ".join(f"{c}: MV {_fmt(dm)}, cost {_fmt(dc)}" for c, dm, dc, _ in diffs)
            or "no subtotals",
            _status(ok),
        )

        unparsed = len(p.get("pdf_unparsed_lines", pd.DataFrame()))
        pm = p["pdf_page_map"]
        inv_pages = sorted(int(x) for x in pm.loc[pm["section"] == "investments", "printed_page"])
        self.add(
            "COMP-04",
            "Portfolio completeness",
            "No line on the investment pages was left unexplained",
            "Unparsed-line log of the extractor must be empty; investment pages located by header",
            f"0 unparsed; pages {list(self.cfg.annual_report.pages_investments)}",
            f"{unparsed} unparsed; pages {inv_pages}",
            _status(
                unparsed == 0
                and tuple(inv_pages) == tuple(self.cfg.annual_report.pages_investments)
            ),
        )

        self._reextract_pdf(inv_pages, pm)

        na = p["pdf_net_assets"]
        get = lambda role: [D(x) for x in na.loc[na["role"] == role, "amount_eur"]]
        assets, liabilities = sum(get("asset_item")), sum(get("liability_item"))
        nav = get("net_assets")[0]
        classes = sum(D(x) for x in p["pdf_share_classes"]["net_assets_eur"])
        self.add(
            "COMP-05",
            "Portfolio completeness",
            "Statement of net assets casts and agrees to share-class net assets",
            "Σ asset lines − Σ liability lines = net assets = Σ share-class net assets",
            _fmt(nav),
            f"assets − liabilities {_fmt(assets - liabilities)}; share classes {_fmt(classes)}",
            _status(assets - liabilities == nav == classes),
            float(assets - liabilities - nav),
        )

    def _reextract_pdf(self, pages: list[int], pm: pd.DataFrame) -> None:
        """Second, geometry-based extraction (pdfplumber words) of the holding lines."""
        if self.inp.pdf_path is None:
            self.add(
                "COMP-06",
                "Portfolio completeness",
                "Independent re-extraction of holdings from the PDF",
                "pdfplumber word-geometry extraction",
                "same count and MV as the production extractor",
                "PDF not cached",
                "NOT_RUN",
            )
            return
        import pdfplumber

        ccys = set(self.fund_fx) | {self.cfg.base_currency}
        money = re.compile(r"^-?\d{1,3}(,\d{3})*\.\d{2}$")
        found: list[tuple[str, Decimal]] = []
        idx_map = {
            int(r.printed_page): int(r.pdf_index)
            for r in pm.itertuples()
            if r.section == "investments"
        }
        with pdfplumber.open(self.inp.pdf_path) as pdf:
            for printed in pages:
                # locate the page by its printed folio ("Annual report NN"), not by trusting an index
                candidates = [idx_map[printed], idx_map[printed] - 1, *range(len(pdf.pages))]
                page = next(
                    pdf.pages[i]
                    for i in candidates
                    if 0 <= i < len(pdf.pages)
                    and re.search(
                        rf"Annual report\s+{printed}\b", pdf.pages[i].extract_text() or ""
                    )
                )
                words = sorted(page.extract_words(), key=lambda w: (round(w["top"]), w["x0"]))
                lines: list[list[dict]] = []
                for w in words:
                    if lines and abs(lines[-1][0]["top"] - w["top"]) <= 2.5:
                        lines[-1].append(w)
                    else:
                        lines.append([w])
                for line in lines:
                    toks = [w["text"] for w in sorted(line, key=lambda w: w["x0"])]
                    if (
                        len(toks) >= 6
                        and toks[0] in ccys
                        and re.fullmatch(r"\d{1,3}(,\d{3})*", toks[1])
                        and money.match(toks[-3])
                        and money.match(toks[-2])
                        and re.fullmatch(r"-?\d+\.\d{2}", toks[-1])
                    ):
                        found.append((toks[0], D(toks[-2])))
        n, mv = len(found), sum(x for _, x in found)
        self.add(
            "COMP-06",
            "Portfolio completeness",
            "Independent re-extraction of holdings from the PDF",
            "Second extractor based on word coordinates (not text lines/regex grammar of the production parser)",
            f"{len(self.h)} holdings, MV {_fmt(sum(self.h['mv']))}",
            f"{n} holdings, MV {_fmt(mv)}",
            _status(n == len(self.h) and mv == sum(self.h["mv"])),
            float(mv - sum(self.h["mv"])),
        )

    def valuation(self) -> None:
        v, sql = self.reval, self.inp.sql_valuation.set_index("holding_id")
        priced = v[v["p_ind"].notna()]
        j = priced.set_index("holding_id").join(
            sql[
                [
                    "fund_implied_price_local",
                    "independent_mv_eur",
                    "price_effect_eur",
                    "fx_effect_eur",
                    "price_status",
                ]
            ]
        )
        d_impl = max(
            abs(float(r.implied) - float(r.fund_implied_price_local)) / float(r.implied)
            for r in j.itertuples()
        )
        d_mv = max(abs(float(r.ind_mv) - float(r.independent_mv_eur)) for r in j.itertuples())
        self.add(
            "VAL-01",
            "Portfolio valuation",
            "Fund-implied prices re-derived from quantity, market value and fund FX rate",
            "p_fund = MV_EUR × fund FX / quantity, per holding; compare to SQL",
            "max relative difference < 1e-9",
            f"{len(j)} holdings, max relative difference {d_impl:.2e}",
            _status(d_impl < 1e-9),
            d_impl,
        )
        self.add(
            "VAL-02",
            "Portfolio valuation",
            "Independent market values re-performed from raw market data",
            "MV = quantity × (unadjusted close × post-valuation split factor × unit multiplier) / ECB rate; compare to SQL",
            "max |difference| < EUR 0.01",
            f"{len(j)} holdings, max |difference| EUR {d_mv:.6f}",
            _status(d_mv < 0.01),
            d_mv,
        )
        mism = [
            (h, r.status, sql.loc[h, "price_status"])
            for h, r in v.set_index("holding_id").iterrows()
            if r.status != sql.loc[h, "price_status"]
        ]
        counts = v["status"].value_counts().to_dict()
        self.add(
            "VAL-03",
            "Portfolio valuation",
            "Price-test conclusions re-derived independently",
            f"|p_ind / p_fund − 1| ≤ {self.tol['price_agree_rel']:.2%} AGREED, ≤ {self.tol['price_exception_rel']:.2%} WITHIN_TOLERANCE",
            "same status as SQL for every holding",
            f"{counts}; {len(mism)} mismatches",
            _status(not mism),
            detail="; ".join(f"{a}: {b} vs {c}" for a, b, c in mism),
        )
        resid = max(abs(r.price_eff + r.fx_eff - r.val_diff) for r in priced.itertuples())
        tot = {
            k: float(sum(priced[c]))
            for k, c in (("price", "price_eff"), ("fx", "fx_eff"), ("total", "val_diff"))
        }
        h = self.inp.sql_headline
        d_tot = max(abs(tot["price"] - h["price_effect_eur"]), abs(tot["fx"] - h["fx_effect_eur"]))
        self.add(
            "VAL-04",
            "Price/FX decomposition",
            "Valuation difference splits exactly into a price and an FX effect",
            "price = q(p − p_fund)/f; FX = q·p(1/e − 1/f); check price + FX = total per holding and totals vs SQL",
            "residual 0; totals agree to EUR 0.01",
            f"max residual EUR {float(resid):.2e}; price {_fmt(tot['price'])}, FX {_fmt(tot['fx'])}, total {_fmt(tot['total'])}",
            _status(resid < Decimal("1e-6") and d_tot < 0.01),
            d_tot,
        )
        inter = sum(
            r.q * (r.p_ind - r.implied) * (1 / r.ecb - 1 / r.fund_fx) for r in priced.itertuples()
        )
        self.add(
            "VAL-05",
            "Price/FX decomposition",
            "Path dependence of the decomposition is immaterial",
            "Interaction term q(p − p_fund)(1/e − 1/f) = difference between 'price first' and 'FX first' orderings",
            f"< clearly trivial (EUR {_fmt(h['clearly_trivial_eur'])})",
            f"EUR {float(inter):.4f}",
            _status(abs(inter) < Decimal(str(h["clearly_trivial_eur"]))),
            float(inter),
        )

    def nav(self) -> None:
        p, h = self.inp.processed, self.inp.sql_headline
        na = p["pdf_net_assets"].set_index("line_item")
        role = p["pdf_net_assets"].set_index("role")
        nav = D(
            p["pdf_net_assets"]
            .loc[p["pdf_net_assets"]["role"] == "net_assets", "amount_eur"]
            .iloc[0]
        )
        cash = D(na.loc["Cash at banks", "amount_eur"])
        other_assets = sum(
            D(r.amount_eur)
            for r in p["pdf_net_assets"].itertuples()
            if r.role == "asset_item"
            and r.line_item not in ("Securities portfolio at market value", "Cash at banks")
        )
        liabilities = D(role.loc["total_liabilities", "amount_eur"])
        other = other_assets - liabilities
        target_other = Decimal(f"{self.cfg.control_totals['other_net_assets']:.2f}")
        securities = sum(self.h["mv"])
        self.add(
            "NAV-01",
            "NAV reconciliation",
            "Reported NAV re-cast from its components",
            "Securities + cash + (other assets − liabilities) = NAV; other net assets vs control total",
            f"NAV {_fmt(nav)}; other {_fmt(target_other)}",
            f"{_fmt(securities + cash + other)}; other {_fmt(other)}",
            _status(securities + cash + other == nav and other == target_other),
            float(securities + cash + other - nav),
        )
        v = self.reval
        ind_sec = sum((r.ind_mv if r.ind_mv is not None else r.mv) for r in v.itertuples())
        ind_nav = ind_sec + cash + other
        diff = ind_nav - nav
        d_sql = abs(float(ind_nav) - h["independent_nav_eur"])
        self.add(
            "NAV-02",
            "NAV reconciliation",
            "Independent NAV re-performed",
            "Σ independent MV (primary-priced) + Σ reported MV (no primary price) + cash + other net assets; compare to SQL",
            f"SQL {_fmt(h['independent_nav_eur'])}",
            f"{_fmt(ind_nav)} (difference to reported {_fmt(diff)}, {float(diff / nav):.4%})",
            _status(d_sql < 0.01),
            d_sql,
        )
        thr = self.tol["nav_error_threshold_rel"]
        ok = abs(float(diff / nav)) <= thr
        self.add(
            "NAV-03",
            "NAV reconciliation",
            "NAV difference assessed against the NAV-error threshold",
            "CSSF Circular 24/856 tolerance (UCITS equity: 0.5%–1% of NAV; 0.5% applied)",
            f"|difference| ≤ {thr:.2%}",
            f"{float(diff / nav):.4%} → {'WITHIN_THRESHOLD' if ok else 'BREACH'}",
            _status(
                ok and h["nav_error_threshold_status"] == ("WITHIN_THRESHOLD" if ok else "BREACH")
            ),
        )
        res = []
        for r in p["pdf_share_classes"].itertuples():
            calc = (D(r.net_assets_eur) / D(r.shares_outstanding)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            res.append((r.share_class, calc, D(r.nav_per_share)))
        self.add(
            "NAV-04",
            "NAV reconciliation",
            "NAV per share recalculated for each share class",
            "Class net assets / shares outstanding, rounded half-up to 2 dp",
            "equal to published NAV per share",
            "; ".join(f"{c}: {a} vs {b}" for c, a, b in res),
            _status(all(a == b for _, a, b in res)),
        )

        if (
            self.inp.sql_alt is not None
            and not self.inp.sql_alt.empty
            and h.get("independent_nav_incl_secondary_eur") is not None
        ):
            alt = self.inp.sql_alt
            ok_rows = alt[
                alt["secondary_evidence_conclusion"].isin(
                    ["AGREED_SECONDARY_SOURCE", "WITHIN_TOLERANCE_SECONDARY_SOURCE"]
                )
            ]
            adj = Decimal(0)
            for r in ok_rows.itertuples():
                base = v.set_index("holding_id").loc[r.holding_id]
                p_sec = Decimal(str(r.secondary_close_local))
                adj += base.q * p_sec / base.ecb - base.mv
            incl = ind_nav + adj
            d = abs(float(incl) - h["independent_nav_incl_secondary_eur"])
            self.add(
                "NAV-05",
                "NAV reconciliation",
                "NAV bridge step including secondary price evidence re-performed",
                "Baseline independent NAV + Σ (q × secondary close / ECB rate − reported MV) for secondary-evidence holdings",
                f"SQL {_fmt(h['independent_nav_incl_secondary_eur'])}",
                f"{_fmt(incl)} (secondary step {_fmt(adj)})",
                _status(d < 0.01),
                d,
            )

    def prices(self) -> None:
        v = self.reval
        priced = v[v["p_ind"].notna()]
        wd = self.vd.strftime("%A")
        off = priced[priced["price_date"] != self.vd]
        self.add(
            "PRC-01",
            "Valuation date alignment",
            "Every primary price is the close of the valuation date itself",
            f"Selected price date = {self.vd} ({wd}) for each priced holding",
            "0 holdings priced on another date",
            f"{len(off)} of {len(priced)} on another date",
            _status(off.empty and self.vd.weekday() < 5),
            detail=", ".join(off["ticker"]),
        )
        missing = v[v["p_ind"].isna()]
        targets = (
            set(
                self.inp.alt_targets.loc[
                    self.inp.alt_targets.get("role", pd.Series(dtype=str)) == "TARGET",
                    "pdf_description",
                ]
            )
            if not self.inp.alt_targets.empty
            else set()
        )
        uncovered = [d for d in missing["description"] if d not in targets]
        self.add(
            "PRC-02",
            "Missing and stale prices",
            "Holdings without a primary price are identified and routed to alternative procedures",
            "List holdings with no close on or before the valuation date; each must be a target for secondary evidence",
            "every missing price has an alternative-evidence route",
            f"{len(missing)} missing: {', '.join(missing['description']) or 'none'}",
            _status(not uncovered),
            detail=f"not routed: {uncovered}" if uncovered else "",
        )
        stale = priced[priced["price_date"] < self.vd]
        zero = priced[priced["volume"].fillna(0) <= 0]
        self.add(
            "PRC-03",
            "Missing and stale prices",
            "No stale or zero-volume prices are used",
            "Price date < valuation date (stale) or volume = 0 on the price date",
            "0 stale, 0 zero-volume",
            f"{len(stale)} stale, {len(zero)} zero-volume",
            _status(stale.empty and zero.empty),
        )
        y = self.inp.yahoo_prices
        if y is not None:
            y = y.copy()
            y["price_date"] = pd.to_datetime(y["price_date"]).dt.date
            prev = (
                y[y["price_date"] < self.vd]
                .sort_values("price_date")
                .groupby("ticker")
                .tail(1)
                .set_index("ticker")["close"]
            )
            moves = {
                t: priced.set_index("ticker").loc[t, "close_raw"] / prev[t] - 1
                for t in priced["ticker"]
                if t in prev.index
            }
            big = {t: m for t, m in moves.items() if abs(m) > 0.10}
            self.add(
                "PRC-04",
                "Historical market prices",
                "Valuation-date closes are plausible versus the prior session",
                "Day-on-day move of each selected close; flag |move| > 10% for review (data errors, unit changes)",
                "no unexplained jumps",
                f"max |move| {max(abs(m) for m in moves.values()):.2%}; {len(big)} flagged",
                _status(not big, warn=False),
                detail=", ".join(f"{t} {m:.1%}" for t, m in big.items()),
            )
        used_adj = 0
        for r in priced.itertuples():
            if r.adj_close_raw is not None and abs(r.adj_close_raw - r.close_raw) > 1e-9:
                used_adj += int(abs(float(r.p_ind) - r.adj_close_raw * float(r.multiplier)) < 1e-12)
        differs = sum(
            1
            for r in priced.itertuples()
            if r.adj_close_raw is not None and abs(r.adj_close_raw - r.close_raw) > 1e-9
        )
        self.add(
            "PRC-05",
            "Historical market prices",
            "Unadjusted closes are used (not dividend-adjusted 'Adj Close')",
            "Where Yahoo's Adj Close differs from Close on the valuation date, the price used must equal Close",
            "0 holdings valued at Adj Close",
            f"{differs} holdings where Adj Close ≠ Close; {used_adj} valued at Adj Close",
            _status(used_adj == 0),
        )

    def fx(self) -> None:
        e = self.inp.ecb
        if e is None:
            self.add(
                "FX-01",
                "FX conventions",
                "ECB convention",
                "-",
                "-",
                "ECB data not cached",
                "NOT_RUN",
            )
            return
        keys = sorted(set(e["KEY"]))
        convention_ok = all(
            re.fullmatch(r"EXR\.D\.[A-Z]{3}\.EUR\.SP00\.A", k) for k in keys
        ) and set(e["CURRENCY_DENOM"]) == {"EUR"}
        fx_lines = self.inp.processed["pdf_fx_rates"]
        eur_lines = fx_lines[fx_lines["base_currency"] == "EUR"]
        held = sorted(set(self.h["currency"]) - {"EUR"})
        gaps = {
            c: float(self.ecb_sel[c][1] / self.fund_fx[c] - 1) * 1e4
            for c in held
            if c in self.ecb_sel
        }
        self.add(
            "FX-01",
            "FX conventions",
            "ECB and fund rates use the same quotation (foreign currency per 1 EUR)",
            "ECB series key EXR.D.<CCY>.EUR.SP00.A (denominator EUR); fund note 2 k) '1 EUR = x CCY'; compare levels",
            "same convention; held-currency gaps ≤ 50 bp",
            f"{len(keys)} ECB series, denominator EUR: {convention_ok}; fund lines base EUR: {len(eur_lines)}; gaps (bp) "
            + ", ".join(f"{c} {g:+.1f}" for c, g in gaps.items()),
            _status(
                convention_ok
                and all(abs(g) <= self.tol["fx_exception_rel"] * 1e4 for g in gaps.values())
            ),
        )
        v = self.reval
        nonEUR = v[(v["currency"] != "EUR") & v["p_ind"].notna()]
        divide = max(abs(float(r.q * r.p_ind / r.fund_fx / r.mv - 1)) for r in nonEUR.itertuples())
        multiply = min(
            abs(float(r.q * r.p_ind * r.fund_fx / r.mv - 1)) for r in nonEUR.itertuples()
        )
        self.add(
            "FX-02",
            "FX conventions",
            "Direction of the FX conversion is proven, not assumed",
            "Revalue every non-EUR holding as q·p / rate (convention used) and as q·p × rate (inverted)",
            "divide: all within 10 bp; inverted: all fail",
            f"divide: max error {divide * 1e4:.4f} bp; inverted: min error {multiply:.1%}",
            _status(divide <= self.tol["price_agree_rel"] and multiply > 0.05),
        )
        dates = {c: d for c, (d, _) in self.ecb_sel.items() if c != "EUR"}
        off = {c: d for c, d in dates.items() if d != self.vd}
        title = e["TITLE_COMPL"].iloc[0] if "TITLE_COMPL" in e else ""
        self.add(
            "FX-03",
            "Valuation date alignment",
            "ECB reference rates are those of the valuation date",
            "Last ECB observation on or before the valuation date, per currency",
            f"all dated {self.vd}",
            f"{len(dates) - len(off)}/{len(dates)} dated {self.vd}; fixing time: {'2.15 pm (C.E.T.)' if '2.15 pm' in title else title[:40]}",
            _status(not off),
            detail=str(off) if off else "",
        )
        usd = fx_lines[fx_lines["base_currency"] == "USD"].set_index("quote_currency")["rate"]
        checks = []
        if "EUR" in usd.index and "USD" in self.fund_fx:
            checks.append(("EUR/USD × USD/EUR", float(self.fund_fx["USD"] * D(usd["EUR"])), 1.0))
        if "CAD" in usd.index and {"USD", "CAD"} <= set(self.fund_fx):
            checks.append(
                (
                    "EUR→CAD via USD",
                    float(self.fund_fx["USD"] * D(usd["CAD"])),
                    float(self.fund_fx["CAD"]),
                )
            )
        worst = max((abs(a / b - 1) for _, a, b in checks), default=0.0)
        self.add(
            "FX-04",
            "FX conventions",
            "Fund FX table is internally consistent (cross rates)",
            "USD-based lines in note 2 k) recomputed from EUR-based lines",
            "relative difference < 1e-6",
            "; ".join(f"{n}: {a:.7f} vs {b:.7f}" for n, a, b in checks) or "no cross rates",
            _status(worst < 1e-6),
            worst,
        )
        exp = self.h.groupby("currency")["mv"].sum()
        eff = {
            c: float(exp[c] * (self.fund_fx[c] / self.ecb_sel[c][1] - 1))
            for c in held
            if c in self.ecb_sel
        }
        ctt = self.inp.sql_headline["clearly_trivial_eur"]
        self.add(
            "FX-05",
            "FX conventions",
            "Size of the FX-source (timing) effect by currency",
            "Exposure × (fund rate / ECB rate − 1): effect of a 14:15 CET ECB fixing vs the fund's closing rate",
            f"total below clearly trivial (EUR {_fmt(ctt)})",
            f"total {_fmt(sum(eff.values()))}; "
            + ", ".join(f"{c} {_fmt(x)}" for c, x in sorted(eff.items(), key=lambda t: t[1])),
            _status(abs(sum(eff.values())) < ctt),
            sum(eff.values()),
        )

    def units(self) -> None:
        v = self.reval
        meta = self.inp.yahoo_meta.set_index("ticker") if self.inp.yahoo_meta is not None else None
        gbp = v[v["currency"] == "GBP"]
        rows = []
        for r in gbp.itertuples():
            src = (
                meta.loc[r.ticker, "quote_currency_source"]
                if meta is not None and r.ticker in meta.index
                else None
            )
            ratio_raw = (r.close_raw / float(r.implied)) if pd.notna(r.close_raw) else None
            rows.append((r.ticker, src, float(r.multiplier), ratio_raw))
        units_ok = all(src == "GBp" and mult == 0.01 for _, src, mult, _ in rows)
        priced = [x for x in rows if x[3] is not None]
        raw_ok = all(99 <= x[3] <= 101 for x in priced)
        self.add(
            "UNIT-01",
            "GBP vs GBp",
            "London prices are quoted in pence and converted to pounds exactly once",
            "Yahoo quote currency must be 'GBp' and the master multiplier 0.01 for every GBP holding; the raw close / fund-implied price must be ≈ 100",
            "GBp + 0.01 for all; raw ratio in [99, 101]",
            f"{sum(1 for x in rows if x[1] == 'GBp')}/{len(rows)} GBp, multiplier 0.01: {all(x[2] == 0.01 for x in rows)}; "
            f"raw ratio range {min(x[3] for x in priced):.4f}–{max(x[3] for x in priced):.4f} ({len(priced)} priced)",
            _status(units_ok and raw_ok),
        )
        other = v[(v["currency"] != "GBP")]
        bad = []
        for r in other.itertuples():
            src = (
                meta.loc[r.ticker, "quote_currency_source"]
                if meta is not None and r.ticker in meta.index
                else None
            )
            if src != r.currency or float(r.multiplier) != 1.0:
                bad.append(f"{r.ticker}: {src} ×{r.multiplier}")
        self.add(
            "UNIT-02",
            "GBP vs GBp",
            "All other holdings are quoted in their trading currency, unscaled",
            "Yahoo quote currency = holding currency and multiplier = 1",
            "0 mismatches",
            f"{len(bad)} mismatches",
            _status(not bad),
            detail="; ".join(bad),
        )

    def corporate_actions(self) -> None:
        s = self.inp.yahoo_splits
        n_after = 0
        detail = ""
        if s is not None and not s.empty:
            s = s.copy()
            s["split_date"] = pd.to_datetime(s["split_date"]).dt.date
            after = s[s["split_date"] > self.vd]
            n_after = len(after)
            sql = self.inp.sql_valuation.set_index("yahoo_ticker")
            mism = [
                t
                for t, g in after.groupby("ticker")
                if t in sql.index
                and abs(
                    float(sql.loc[t, "split_factor_post_valuation"])
                    - float(g["split_ratio"].prod())
                )
                > 1e-12
            ]
            detail = f"tickers: {sorted(after['ticker'].unique())}; factor mismatches: {mism}"
            ok = not mism
        else:
            ok = True
        y = self.inp.yahoo_prices
        manifest_window = None
        if y is not None:
            manifest_window = f"{y['price_date'].min()}..{y['price_date'].max()}"
        self.add(
            "CA-01",
            "Corporate actions and splits",
            "Splits after the valuation date are reversed (Yahoo Close is split-adjusted)",
            "Split events fetched from the valuation date to the run date; SQL reversal factor must equal the product of ratios",
            "factor applied to every post-valuation split",
            f"{n_after} post-valuation split(s) found (history to run date)",
            _status(ok),
            detail=detail,
        )
        if y is not None:
            y = y.copy()
            y["price_date"] = pd.to_datetime(y["price_date"]).dt.date
            divs = y[y["dividend"].fillna(0) > 0]
            on_vd = divs[divs["price_date"] == self.vd]
            lines = []
            for r in on_vd.itertuples():
                hrow = self.reval[self.reval["ticker"] == r.ticker]
                q = hrow["q"].iloc[0] if not hrow.empty else None
                st = hrow["status"].iloc[0] if not hrow.empty else None
                lines.append(
                    f"{r.ticker} {r.dividend} on {r.price_date}: holding {q} sh → accrual ≈ EUR {_fmt(q * Decimal(str(r.dividend)) if q else None)}; ex-div close price test {st}"
                )
            receivable = (
                self.inp.processed["pdf_net_assets"]
                .set_index("line_item")["amount_eur"]
                .get("Income receivable on portfolio")
            )
            self.add(
                "CA-02",
                "Corporate actions and splits",
                "Ex-dividend dates around the valuation date are handled",
                "Dividends with ex-date in the price window; an ex-date ON the valuation date requires an ex-dividend price and a dividend receivable",
                "ex-div price agreed; receivable recognised",
                f"{len(divs)} ex-date(s) in window {manifest_window}; on valuation date: {'; '.join(lines) or 'none'}; income receivable on portfolio EUR {_fmt(D(receivable))}",
                _status(
                    all("AGREED" in l for l in lines) and (not lines or D(receivable) > 0),
                    warn=bool(lines),
                ),
                detail="WARN = confirm the dividend is included in 'Income receivable on portfolio' (custodian income report)"
                if lines
                else "",
            )
        ev = self.inp.corporate_events
        if ev is not None and not ev.empty:
            ev = ev.copy()
            ev["d"] = pd.to_datetime(ev["event_date"]).dt.date
            ident = ev[
                ev["event_type"].isin(["INSTRUMENT_EXCHANGE", "ISIN_CHANGE", "TICKER_CHANGE"])
            ]
            master_isins = set(self.inp.master["isin"])
            ok_ident = all(
                (r.new_isin in master_isins)
                for r in ident.itertuples()
                if r.d <= self.vd and r.new_isin
            )
            post = ev[
                (ev["d"] > self.vd)
                & ev["event_type"].isin(["DELISTING", "CANCELLATION", "SUSPENSION"])
            ]
            self.add(
                "CA-03",
                "Corporate actions and splits",
                "Identifier changes before, and delistings after, the valuation date are reflected",
                "Corporate-events register: instruments exchanged before the valuation date must be mapped to the new ISIN; delistings after it explain missing primary prices",
                "new ISINs mapped; post-valuation delistings routed to alternative evidence",
                f"{len(ident)} identifier event(s) (new ISIN mapped: {ok_ident}); {len(post)} post-valuation delisting/suspension event(s): "
                + "; ".join(
                    f"{r.pdf_description} {r.event_type} {r.event_date}" for r in post.itertuples()
                ),
                _status(ok_ident),
            )

    def materiality(self) -> None:
        h, mat = self.inp.sql_headline, self.cfg.materiality
        nav = Decimal(f"{self.cfg.control_totals['total_net_assets']:.2f}")
        om = nav * Decimal(str(mat["overall_pct"]))
        pm = om * Decimal(str(mat["performance_pct_of_overall"]))
        ctt = om * Decimal(str(mat["clearly_trivial_pct_of_overall"]))
        d = max(
            abs(float(om) - h["overall_materiality_eur"]),
            abs(float(pm) - h["performance_materiality_eur"]),
            abs(float(ctt) - h["clearly_trivial_eur"]),
        )
        self.add(
            "MAT-01",
            "Materiality",
            "Materiality levels recomputed",
            f"OM = {float(mat['overall_pct']):.2%} × NAV; PM = {float(mat['performance_pct_of_overall']):.0%} × OM; CTT = {float(mat['clearly_trivial_pct_of_overall']):.0%} × OM",
            f"SQL OM {_fmt(h['overall_materiality_eur'])} / PM {_fmt(h['performance_materiality_eur'])} / CTT {_fmt(h['clearly_trivial_eur'])}",
            f"OM {_fmt(om)} / PM {_fmt(pm)} / CTT {_fmt(ctt)}",
            _status(d < 0.01),
            d,
        )

        def band(x: float) -> str:
            x = abs(x)
            return (
                "CLEARLY_TRIVIAL"
                if x <= float(ctt)
                else "BELOW_PERFORMANCE_MATERIALITY"
                if x <= float(pm)
                else "BELOW_OVERALL_MATERIALITY"
                if x <= float(om)
                else "MATERIAL"
            )

        unver = float(sum(r.mv for r in self.reval.itertuples() if r.p_ind is None))
        mine = (
            band(h["nav_diff_eur"]),
            "CLEARLY_TRIVIAL" if abs(h["price_effect_eur"]) <= float(ctt) else "x",
            "BELOW_PERFORMANCE_MATERIALITY"
            if unver <= float(pm)
            else "ABOVE_PERFORMANCE_MATERIALITY",
        )
        theirs = (
            h["materiality_assessment"],
            h["pricing_difference_assessment"],
            h["unverified_exposure_assessment"],
        )
        self.add(
            "MAT-02",
            "Materiality",
            "Materiality conclusions re-derived",
            "Classify NAV difference, price effect and unverified exposure against CTT / PM / OM",
            f"SQL: {', '.join(theirs)}",
            f"re-performed: {', '.join(mine)} (unverified EUR {_fmt(unver)})",
            _status(mine == theirs),
        )

    def mapping(self) -> None:
        m = self.inp.master
        bad = [i for i in m["isin"] if not isin_valid(i)]
        self.add(
            "MAP-01",
            "Security identifier mapping",
            "ISINs are well-formed (independent ISO 6166 check-digit implementation)",
            "Luhn check over the letter-expanded ISIN",
            f"{len(m)}/{len(m)} valid",
            f"{len(m) - len(bad)}/{len(m)} valid",
            _status(not bad),
            detail=", ".join(bad),
        )
        dups = {c: int(m[c].duplicated().sum()) for c in ("isin", "yahoo_ticker")}
        self.add(
            "MAP-02",
            "Security identifier mapping",
            "Mapping is one-to-one",
            "No duplicate ISIN or ticker across the security master",
            "0 duplicates",
            str(dups),
            _status(sum(dups.values()) == 0),
        )
        country = m[m["isin"].str[:2] != m["domicile_iso2"]]
        self.add(
            "MAP-03",
            "Security identifier mapping",
            "ISIN country prefix agrees with the domicile used for the geographical classification",
            "Compare ISIN prefix with domicile_iso2 (differences are possible, e.g. dual-listed issuers, and must be explained)",
            "0 unexplained differences",
            f"{len(country)} differences",
            _status(country.empty, warn=False),
            detail=", ".join(country["pdf_description"]),
        )
        meta = self.inp.yahoo_meta.set_index("ticker") if self.inp.yahoo_meta is not None else None
        low = []
        if meta is not None:
            for r in m.itertuples():
                if r.yahoo_ticker not in meta.index:
                    continue
                ratio, contained = name_match(
                    r.pdf_description, meta.loc[r.yahoo_ticker, "long_name"]
                )
                if ratio < self.tol["name_similarity_min"] and not contained:
                    low.append(
                        (
                            r.pdf_description,
                            meta.loc[r.yahoo_ticker, "long_name"],
                            round(ratio, 2),
                            r.mapping_method,
                        )
                    )
        unexplained = [x for x in low if x[3] != "ANALYST_MANUAL_REVIEW"]
        self.add(
            "MAP-04",
            "Security identifier mapping",
            "Issuer names agree between the report and the price source",
            f"difflib similarity ≥ {self.tol['name_similarity_min']} or token containment (a different algorithm from the SQL Jaro-Winkler test)",
            "every low match has a documented manual review",
            f"{len(low)} low matches, {len(unexplained)} without manual review",
            _status(not unexplained, warn=bool(low)),
            detail="; ".join(f"{a} ↔ {b} ({c}, {d})" for a, b, c, d in low),
        )
        exch_bad = []
        if meta is not None:
            for r in m.itertuples():
                if r.yahoo_ticker in meta.index and pd.notna(
                    meta.loc[r.yahoo_ticker, "exchange_code"]
                ):
                    exp = MIC_TO_YAHOO.get(r.exchange_mic)
                    if exp != meta.loc[r.yahoo_ticker, "exchange_code"]:
                        exch_bad.append(
                            f"{r.yahoo_ticker}: MIC {r.exchange_mic} vs Yahoo {meta.loc[r.yahoo_ticker, 'exchange_code']}"
                        )
        self.add(
            "MAP-05",
            "Security identifier mapping",
            "Listing venue in the master agrees with the price source",
            "ISO 10383 MIC → expected Yahoo exchange code",
            "0 mismatches",
            f"{len(exch_bad)} mismatches",
            _status(not exch_bad),
            detail="; ".join(exch_bad),
        )
        v = self.reval
        priced = v[v["p_ind"].notna()]
        worst = max(abs(x) for x in priced["rel_diff"])
        self.add(
            "MAP-06",
            "Security identifier mapping",
            "Price agreement corroborates each mapping",
            "A wrong instrument (e.g. bearer vs participation share) would not price to the fund's value; largest |difference| across mapped holdings",
            f"≤ {self.tol['price_agree_rel'] * 1e4:.0f} bp",
            f"{worst * 1e4:.4f} bp over {len(priced)} holdings",
            _status(worst <= self.tol["price_agree_rel"]),
            worst * 1e4,
        )

    def alternative_evidence(self) -> None:
        sp, dl, sql = self.inp.secondary_prices, self.inp.dealings, self.inp.sql_alt
        if sp is None or dl is None or sql is None or sql.empty:
            self.add(
                "ALT-01",
                "Alternative price evidence",
                "Secondary evidence re-performed",
                "-",
                "-",
                "evidence not cached",
                "NOT_RUN",
            )
            return
        sp = sp.copy()
        sp["price_date"] = pd.to_datetime(sp["price_date"]).dt.date
        on_vd = sp[sp["price_date"] == self.vd].set_index("yahoo_ticker")
        targets = self.inp.alt_targets
        sample = targets[targets["role"] == "RELIABILITY_SAMPLE"]["yahoo_ticker"]
        comp = []
        for t in sample:
            if t in on_vd.index and t in self.prices_sel:
                comp.append(
                    (
                        t,
                        float(on_vd.loc[t, "close"])
                        / (self.prices_sel[t]["close"] * self.prices_sel[t]["split_factor"])
                        - 1,
                    )
                )
        agree = sum(abs(x) <= self.tol["price_agree_rel"] for _, x in comp)
        n_min = int(self.tol.get("secondary_reliability_min_sample", 5))
        reliable = len(comp) >= n_min and agree == len(comp)
        self.add(
            "ALT-01",
            "Alternative price evidence",
            "Secondary vendor is reliable before it is relied upon",
            "Compare the vendor's valuation-date close with the primary close for every other LSE holding it covers",
            f"≥ {n_min} compared, all within {self.tol['price_agree_rel'] * 1e4:.0f} bp; SQL: {self.inp.sql_headline.get('secondary_vendor_reliability')}",
            f"{agree}/{len(comp)} agree (max |diff| {max(abs(x) for _, x in comp) * 1e4:.4f} bp); {len(sample) - len(comp)} not covered by vendor",
            _status(
                reliable and self.inp.sql_headline.get("secondary_vendor_reliability") == "RELIABLE"
            ),
        )
        dl = dl.copy()
        dl["dealing_date"] = pd.to_datetime(dl["dealing_date"]).dt.date
        for r in sql.itertuples():
            base = self.reval.set_index("holding_id").loc[r.holding_id]
            ticker = base.ticker
            sec = (
                round(
                    float(on_vd.loc[ticker, "close"])
                    * (0.01 if on_vd.loc[ticker, "quote_unit"] == "GBp" else 1.0),
                    10,
                )
                if ticker in on_vd.index
                else None
            )
            rd = sec / float(base.implied) - 1 if sec is not None else None
            self.add(
                "ALT-02",
                "Alternative price evidence",
                f"{r.description}: secondary close vs fund-implied price",
                "Vendor valuation-date close (pence → pounds) / fund-implied price − 1; the fund-implied price is the item tested, never evidence",
                f"within {self.tol['price_agree_rel'] * 1e4:.0f} bp",
                f"close {sec} vs implied {float(base.implied):.6f}: {rd * 1e4:+.4f} bp"
                if rd is not None
                else "no close",
                _status(
                    rd is not None
                    and abs(rd) <= self.tol["price_agree_rel"]
                    and abs(rd * 1e4 - float(r.secondary_diff_bp)) < 1e-6
                ),
            )
            rows = dl[
                (dl["pdf_description"] == r.description)
                & (dl["dealing_date"] == self.vd)
                & (dl["price_unit"] == r.currency)
            ]
            lo, hi = rows["price_low"].min(), rows["price_high"].max()
            single = rows[(rows["price_high"] == rows["price_low"]) & rows["quantity"].notna()]
            vwap = (
                float((single["quantity"] * single["price_low"]).sum() / single["quantity"].sum())
                if not single.empty
                else float("nan")
            )
            q, f, implied = base.q, base.fund_fx, base.implied
            m_lo = float(q * (Decimal(str(lo)) - implied) / f)
            m_hi = float(q * (Decimal(str(hi)) - implied) / f)
            ctt = self.inp.sql_headline["clearly_trivial_eur"]
            d_sql = max(
                abs(m_lo - r.misstatement_at_range_low_eur),
                abs(m_hi - r.misstatement_at_range_high_eur),
            )
            self.add(
                "ALT-03",
                "Alternative price evidence",
                f"{r.description}: possible misstatement bounded by prices traded on the valuation date",
                "From the raw Form 8.3 / 8.5 / 8 (DD) dealing rows dated 30-Jun-2026: lowest and highest traded price, VWAP; value the holding at each bound",
                f"bounds ≤ clearly trivial (EUR {_fmt(ctt)}); agree to SQL",
                f"{rows['announcement_id'].nunique()} disclosures, {len(rows)} rows, range {lo}–{hi} GBP, VWAP {vwap:.4f}; "
                f"misstatement EUR {m_lo:,.2f} to {m_hi:,.2f}",
                _status(max(abs(m_lo), abs(m_hi)) <= ctt and d_sql < 0.01),
                d_sql,
            )
        h = self.inp.sql_headline
        primary_cov = float(
            sum(r.mv for r in self.reval.itertuples() if r.p_ind is not None)
            / sum(self.reval["mv"])
        )
        self.add(
            "ALT-04",
            "Alternative price evidence",
            "Headline coverage counts only independent primary evidence",
            "Coverage = MV of holdings with a primary-source close / total securities; secondary evidence reported separately; the fund's own price is never counted",
            f"SQL coverage {h['coverage_by_value']:.4%} = primary {h.get('coverage_primary_by_value', float('nan')):.4%}",
            f"re-performed primary coverage {primary_cov:.4%}; secondary tier {h.get('coverage_secondary_by_value', 0):.4%} (not in headline)",
            _status(
                abs(primary_cov - h["coverage_by_value"]) < 1e-12
                and abs(primary_cov - h.get("coverage_primary_by_value", -1)) < 1e-12
            ),
        )

    # -------------------------------------------------------------------------
    def run(self) -> list[Check]:
        steps: list[Callable[[], None]] = [
            self.completeness,
            self.valuation,
            self.nav,
            self.prices,
            self.fx,
            self.units,
            self.corporate_actions,
            self.materiality,
            self.mapping,
            self.alternative_evidence,
        ]
        for step in steps:
            try:
                step()
            except Exception as exc:  # a broken check must be visible, never silently skipped
                self.add(
                    f"ERR-{step.__name__}",
                    step.__name__,
                    "Check could not be executed",
                    "-",
                    "-",
                    f"{type(exc).__name__}: {exc}",
                    "FAIL",
                )
        return self.checks


def run_validation(inputs: ValidationInputs) -> pd.DataFrame:
    checks = Reperformer(inputs).run()
    return pd.DataFrame([asdict(c) for c in checks])


def summarise(df: pd.DataFrame) -> dict:
    counts = df["status"].value_counts().to_dict()
    return {"checks": int(len(df)), **{k: int(v) for k, v in counts.items()}}
