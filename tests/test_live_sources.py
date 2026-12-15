"""Live re-verification against the public endpoints (deselect with -m 'not network').

Confirms the cached evidence still matches the sources: one ECB rate and one
Yahoo close, both for the valuation date.
"""

from datetime import timedelta

import pandas as pd
import pytest

from fundaudit.market.ecb import build_url, parse_ecb_csv
from fundaudit.utils.http import make_session

pytestmark = pytest.mark.network


def test_ecb_live_matches_cache(cfg):
    url, params = build_url(cfg.ecb_base_url, ["GBP"], cfg.valuation_date, cfg.valuation_date)
    response = make_session().get(url, params=params, timeout=60)
    response.raise_for_status()
    live = parse_ecb_csv(response.text)
    cached = parse_ecb_csv((cfg.raw_market_dir / "ecb_exr.csv").read_text())
    live_rate = live.loc[live.rate_date == cfg.valuation_date, "rate"].iloc[0]
    cached_rate = cached.loc[
        (cached.currency == "GBP") & (cached.rate_date == cfg.valuation_date), "rate"
    ].iloc[0]
    assert live_rate == pytest.approx(cached_rate)


def test_yahoo_live_matches_cache(cfg):
    yf = pytest.importorskip("yfinance")
    hist = yf.Ticker("SAP.DE").history(
        start=cfg.valuation_date.isoformat(),
        end=(cfg.valuation_date + timedelta(days=1)).isoformat(),
        auto_adjust=False,
    )
    cached = pd.read_csv(cfg.raw_market_dir / "yahoo_prices.csv")
    cached_close = cached[
        (cached.ticker == "SAP.DE") & (cached.price_date == cfg.valuation_date.isoformat())
    ]["close"].iloc[0]
    assert float(hist["Close"].iloc[0]) == pytest.approx(cached_close, rel=1e-6)
