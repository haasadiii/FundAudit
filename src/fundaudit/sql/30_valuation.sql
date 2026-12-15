-- ============================================================================
-- 30 — Independent revaluation of every holding
-- ============================================================================
-- independent MV (EUR) = quantity x independent close (local) / ECB rate
-- The difference to the reported MV is decomposed exactly into:
--   price effect = qty x (independent price - fund-implied price) / fund FX rate
--   FX effect    = qty x independent price x (1/ECB rate - 1/fund FX rate)
-- price effect + FX effect = independent MV - reported MV (identity).

CREATE OR REPLACE VIEW v_holdings_mapped AS
SELECT
    h.*,
    m.isin, m.yahoo_ticker, m.exchange_mic, m.quote_currency, m.price_multiplier,
    m.domicile_iso2, m.domicile_name, m.sector, m.mapping_method, m.manual_review_note,
    m.isin_checksum_valid, m.isin_country,
    (SELECT count(*) FROM ref_security_master m2
      WHERE m2.currency = h.currency AND m2.pdf_description = h.description) AS master_match_count
FROM pdf_holdings h
LEFT JOIN ref_security_master m
       ON m.currency = h.currency AND m.pdf_description = h.description;

CREATE OR REPLACE VIEW v_independent_valuation AS
WITH base AS (
    SELECT
        h.holding_id, h.holding_no, h.currency, h.description, h.isin, h.yahoo_ticker,
        h.exchange_mic, h.sector, h.domicile_name, h.mapping_method,
        h.quantity, h.cost_eur, h.market_value_eur AS reported_mv_eur, h.pct_net_assets,
        h.page, h.line_no,
        CAST(h.quantity AS DOUBLE)         AS q,
        CAST(h.market_value_eur AS DOUBLE) AS mv,
        CASE WHEN h.currency = 'EUR' THEN 1.0 ELSE fr.fund_rate END AS fund_fx_rate,
        fx.ecb_rate, fx.rate_date AS ecb_rate_date,
        ps.price_date, ps.price_age_days, ps.volume, ps.split_factor_post_valuation, ps.split_detail,
        ps.close_as_published,
        ps.close_as_at_valuation * h.price_multiplier AS independent_price_local,
        md.quote_currency_source, md.long_name AS source_long_name, md.fetch_status
    FROM v_holdings_mapped h
    LEFT JOIN (SELECT quote_currency AS currency, CAST(rate AS DOUBLE) AS fund_rate
                 FROM pdf_fx_rates WHERE base_currency = 'EUR') fr ON fr.currency = h.currency
    LEFT JOIN v_fx_selected fx       ON fx.currency = h.currency
    LEFT JOIN v_price_selected ps    ON ps.ticker = h.yahoo_ticker
    LEFT JOIN mkt_ticker_metadata md ON md.ticker = h.yahoo_ticker
),
calc AS (
    SELECT *,
        mv * fund_fx_rate / q                                         AS fund_implied_price_local,
        q * independent_price_local / ecb_rate                        AS independent_mv_eur
    FROM base
),
diffs AS (
    SELECT *,
        independent_price_local / fund_implied_price_local - 1        AS price_rel_diff,
        independent_mv_eur - mv                                       AS valuation_diff_eur,
        q * independent_price_local / fund_fx_rate - mv               AS price_effect_eur,
        q * independent_price_local * (1 / ecb_rate - 1 / fund_fx_rate) AS fx_effect_eur
    FROM calc
),
alt AS (
    -- Alternative procedure where no independent close exists (e.g. delisted
    -- after the valuation date): compare fund-implied price to the corroborative
    -- evidence on file (offer consideration).
    SELECT e.pdf_description, e.currency, e.evidence_type, e.value AS evidence_value,
           e.evidence_date, e.source AS evidence_source, e.url AS evidence_url, e.note AS evidence_note
    FROM ref_manual_evidence e
)
SELECT
    d.holding_id, d.holding_no, d.currency, d.description, d.isin, d.yahoo_ticker, d.exchange_mic,
    d.sector, d.domicile_name, d.mapping_method,
    d.quantity, d.cost_eur, d.reported_mv_eur, d.pct_net_assets,
    d.fund_fx_rate, d.ecb_rate, d.ecb_rate_date,
    d.fund_implied_price_local,
    d.close_as_published, d.split_factor_post_valuation, d.split_detail,
    d.independent_price_local, d.price_date, d.price_age_days, d.volume,
    d.price_rel_diff, d.price_rel_diff * 10000 AS price_diff_bp,
    d.independent_mv_eur, d.valuation_diff_eur, d.price_effect_eur, d.fx_effect_eur,
    d.quote_currency_source, d.source_long_name, d.fetch_status,
    CASE
        WHEN d.yahoo_ticker IS NULL THEN 'UNMAPPED'
        WHEN d.independent_price_local IS NULL THEN 'NOT_VERIFIED'
        ELSE rel_status(d.price_rel_diff, p('price_agree_rel'), p('price_exception_rel'))
    END AS price_status,
    coalesce(d.price_age_days > p('stale_price_days'), FALSE) AS stale_price_flag,
    coalesce(d.volume = 0, FALSE) AS zero_volume_flag,
    a.evidence_type, a.evidence_value, a.evidence_date, a.evidence_source, a.evidence_url, a.evidence_note,
    CASE
        WHEN d.independent_price_local IS NOT NULL OR a.evidence_value IS NULL THEN NULL
        ELSE 1 - d.fund_implied_price_local / a.evidence_value
    END AS discount_to_evidence,
    CASE
        WHEN d.independent_price_local IS NOT NULL THEN NULL
        WHEN a.evidence_value IS NULL THEN 'NO_ALTERNATIVE_EVIDENCE'
        WHEN 1 - d.fund_implied_price_local / a.evidence_value BETWEEN 0 AND p('pending_deal_max_discount')
            THEN 'CORROBORATED'
        ELSE 'NOT_CORROBORATED'
    END AS alternative_procedure_result,
    d.page, d.line_no
FROM diffs d
LEFT JOIN alt a ON a.pdf_description = d.description AND a.currency = d.currency
ORDER BY d.holding_no;

-- Valuation summary by currency and in total.
CREATE OR REPLACE VIEW v_valuation_summary AS
WITH v AS (SELECT * FROM v_independent_valuation),
by_ccy AS (
    SELECT
        currency,
        count(*)                                                        AS holdings,
        count(*) FILTER (WHERE price_status = 'AGREED')                 AS agreed,
        count(*) FILTER (WHERE price_status = 'WITHIN_TOLERANCE')       AS within_tolerance,
        count(*) FILTER (WHERE price_status = 'EXCEPTION')              AS exceptions,
        count(*) FILTER (WHERE price_status IN ('NOT_VERIFIED', 'UNMAPPED')) AS not_verified,
        CAST(sum(reported_mv_eur) AS DOUBLE)                            AS reported_mv_eur,
        sum(CASE WHEN independent_mv_eur IS NOT NULL THEN CAST(reported_mv_eur AS DOUBLE) END) AS verified_reported_mv_eur,
        sum(independent_mv_eur)                                         AS verified_independent_mv_eur,
        coalesce(sum(valuation_diff_eur), 0)                            AS valuation_diff_eur,
        coalesce(sum(price_effect_eur), 0)                              AS price_effect_eur,
        coalesce(sum(fx_effect_eur), 0)                                 AS fx_effect_eur,
        coalesce(sum(CASE WHEN independent_mv_eur IS NULL THEN CAST(reported_mv_eur AS DOUBLE) END), 0) AS unverified_mv_eur
    FROM v GROUP BY currency
)
SELECT *, verified_reported_mv_eur / NULLIF(reported_mv_eur, 0) AS coverage_pct FROM by_ccy
UNION ALL
SELECT
    'TOTAL', sum(holdings), sum(agreed), sum(within_tolerance), sum(exceptions), sum(not_verified),
    sum(reported_mv_eur), sum(verified_reported_mv_eur), sum(verified_independent_mv_eur),
    sum(valuation_diff_eur), sum(price_effect_eur), sum(fx_effect_eur), sum(unverified_mv_eur),
    sum(verified_reported_mv_eur) / NULLIF(sum(reported_mv_eur), 0)
FROM by_ccy
ORDER BY CASE WHEN currency = 'TOTAL' THEN 1 ELSE 0 END, reported_mv_eur DESC;
