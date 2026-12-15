-- ============================================================================
-- 20 — Market data selection: prices and FX rates applicable at valuation date
-- ============================================================================
-- Policy (note 2 b): "last available closing price applicable on the valuation
-- day". We therefore take the last close ON OR BEFORE the valuation date and
-- report its age; a price older than the valuation date is flagged as stale.

CREATE OR REPLACE VIEW v_price_selected AS
WITH ranked AS (
    SELECT p.*, row_number() OVER (PARTITION BY ticker ORDER BY price_date DESC) AS rn
    FROM mkt_prices p
    WHERE price_date <= valuation_date() AND close IS NOT NULL
),
post_val_splits AS (
    -- Yahoo's Close is retro-actively split-adjusted; reverse splits that
    -- happened after the valuation date to recover the price as at that date.
    SELECT ticker,
           product(split_ratio) AS split_factor,
           string_agg(strftime(split_date, '%Y-%m-%d') || ' ratio ' || split_ratio, '; ') AS split_detail
    FROM mkt_splits
    WHERE split_date > valuation_date()
    GROUP BY ticker
)
SELECT
    r.ticker,
    r.price_date,
    r.close                                     AS close_as_published,
    coalesce(s.split_factor, 1.0)               AS split_factor_post_valuation,
    r.close * coalesce(s.split_factor, 1.0)     AS close_as_at_valuation,
    r.volume,
    date_diff('day', r.price_date, valuation_date()) AS price_age_days,
    s.split_detail
FROM ranked r
LEFT JOIN post_val_splits s USING (ticker)
WHERE r.rn = 1;

-- ECB reference rate applicable at the valuation date (last on or before).
CREATE OR REPLACE VIEW v_fx_selected AS
WITH ranked AS (
    SELECT *, row_number() OVER (PARTITION BY currency ORDER BY rate_date DESC) AS rn
    FROM mkt_ecb_fx
    WHERE rate_date <= valuation_date()
)
SELECT currency, rate_date, rate AS ecb_rate, date_diff('day', rate_date, valuation_date()) AS rate_age_days
FROM ranked WHERE rn = 1
UNION ALL
SELECT 'EUR', valuation_date(), 1.0, 0;

-- Fund closing rates (note 2 k) vs ECB reference rates, with portfolio exposure.
CREATE OR REPLACE VIEW v_fx_comparison AS
WITH fund AS (
    SELECT quote_currency AS currency, currency_name, CAST(rate AS DOUBLE) AS fund_rate, page
    FROM pdf_fx_rates WHERE base_currency = 'EUR'
),
exposure AS (
    SELECT currency, count(*) AS holdings, CAST(sum(market_value_eur) AS DOUBLE) AS exposure_eur
    FROM pdf_holdings WHERE currency <> 'EUR' GROUP BY currency
),
universe AS (
    SELECT currency FROM fund UNION SELECT currency FROM exposure
)
SELECT
    u.currency,
    f.currency_name,
    f.fund_rate,
    x.ecb_rate,
    x.rate_date                                   AS ecb_rate_date,
    x.rate_age_days                               AS ecb_rate_age_days,
    x.ecb_rate / f.fund_rate - 1                  AS rel_diff,
    (x.ecb_rate / f.fund_rate - 1) * 10000        AS diff_bp,
    coalesce(e.holdings, 0)                       AS holdings,
    coalesce(e.exposure_eur, 0)                   AS exposure_eur,
    -- EUR effect on the exposure of valuing at the ECB instead of the fund rate
    coalesce(e.exposure_eur, 0) * (f.fund_rate / x.ecb_rate - 1) AS fx_effect_eur,
    CASE
        WHEN f.fund_rate IS NULL THEN 'MISSING_FUND_RATE'
        WHEN x.ecb_rate IS NULL THEN 'NOT_VERIFIED'
        ELSE rel_status(x.ecb_rate / f.fund_rate - 1, p('fx_agree_rel'), p('fx_exception_rel'))
    END                                           AS status,
    'p.' || f.page                                AS source_ref
FROM universe u
LEFT JOIN fund f USING (currency)
LEFT JOIN v_fx_selected x USING (currency)
LEFT JOIN exposure e USING (currency)
ORDER BY coalesce(e.exposure_eur, 0) DESC, u.currency;
