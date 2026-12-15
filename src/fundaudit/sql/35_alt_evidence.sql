-- ============================================================================
-- 35 — Secondary price evidence (holdings with no primary-source close)
-- ============================================================================
-- Evidence hierarchy used for the valuation-date price of each holding:
--   PRIMARY   : automated vendor close for the valuation date (Yahoo Finance)
--   SECONDARY : independent end-of-day vendor close (reliability-tested against
--               the primary source on other holdings) corroborated by the range
--               of prices actually traded on the valuation date, as disclosed
--               under the UK Takeover Code (Forms 8.3 / 8.5 / 8 (DD), RNS)
--   NONE      : no independent evidence
-- The fund-implied price is NEVER evidence of itself: it is only the value
-- being tested. Headline pricing coverage counts PRIMARY evidence only.

-- 1. Reliability of the secondary vendor: compare its valuation-date close with
--    the primary-source close on every other holding it covers.
CREATE OR REPLACE VIEW v_secondary_reliability AS
SELECT
    t.yahoo_ticker,
    t.pdf_description,
    src.symbol                                              AS secondary_symbol,
    src.status                                              AS secondary_fetch_status,
    ps.price_date                                           AS primary_price_date,
    ps.close_as_at_valuation * m.price_multiplier           AS primary_close_local,
    sp.price_date                                           AS secondary_price_date,
    sp.close * CASE sp.quote_unit WHEN 'GBp' THEN 0.01 ELSE 1.0 END AS secondary_close_local,
    sp.volume                                               AS secondary_volume,
    sp.carry_forward_flag,
    (sp.close * CASE sp.quote_unit WHEN 'GBp' THEN 0.01 ELSE 1.0 END)
        / (ps.close_as_at_valuation * m.price_multiplier) - 1 AS rel_diff,
    ((sp.close * CASE sp.quote_unit WHEN 'GBp' THEN 0.01 ELSE 1.0 END)
        / (ps.close_as_at_valuation * m.price_multiplier) - 1) * 10000 AS diff_bp,
    CASE
        WHEN ps.close_as_at_valuation IS NULL THEN 'NO_PRIMARY_PRICE'
        WHEN sp.close IS NULL THEN 'NOT_AVAILABLE'
        ELSE rel_status((sp.close * CASE sp.quote_unit WHEN 'GBp' THEN 0.01 ELSE 1.0 END)
                        / (ps.close_as_at_valuation * m.price_multiplier) - 1,
                        p('price_agree_rel'), p('price_exception_rel'))
    END                                                     AS status,
    sp.url                                                  AS secondary_url
FROM ref_alt_evidence_targets t
LEFT JOIN ref_security_master m     ON m.yahoo_ticker = t.yahoo_ticker
LEFT JOIN mkt_secondary_sources src ON src.yahoo_ticker = t.yahoo_ticker
LEFT JOIN v_price_selected ps       ON ps.ticker = t.yahoo_ticker AND ps.price_date = valuation_date()
LEFT JOIN mkt_secondary_prices sp   ON sp.yahoo_ticker = t.yahoo_ticker AND sp.price_date = valuation_date()
WHERE t.role = 'RELIABILITY_SAMPLE'
ORDER BY t.yahoo_ticker;

CREATE OR REPLACE VIEW v_secondary_reliability_summary AS
SELECT
    count(*)                                                            AS sample_size,
    count(*) FILTER (WHERE status IN ('AGREED', 'WITHIN_TOLERANCE', 'EXCEPTION')) AS compared,
    count(*) FILTER (WHERE status = 'AGREED')                           AS agreed,
    count(*) FILTER (WHERE status = 'WITHIN_TOLERANCE')                 AS within_tolerance,
    count(*) FILTER (WHERE status = 'EXCEPTION')                        AS exceptions,
    count(*) FILTER (WHERE status = 'NOT_AVAILABLE')                    AS not_available,
    max(abs(diff_bp))                                                   AS max_abs_diff_bp,
    CASE
        WHEN count(*) FILTER (WHERE status IN ('AGREED', 'WITHIN_TOLERANCE', 'EXCEPTION')) >= p('secondary_reliability_min_sample')
         AND count(*) FILTER (WHERE status IN ('WITHIN_TOLERANCE', 'EXCEPTION')) = 0
        THEN 'RELIABLE'
        ELSE 'NOT_DEMONSTRATED'
    END                                                                 AS reliability_conclusion
FROM v_secondary_reliability;

-- 2. Prices actually traded on the valuation date (Takeover Code disclosures).
CREATE OR REPLACE VIEW v_dealing_summary AS
SELECT
    currency,
    pdf_description,
    dealing_date,
    count(DISTINCT announcement_id)                                     AS disclosures,
    count(DISTINCT discloser)                                           AS disclosers,
    count(*)                                                            AS dealing_rows,
    min(price_low)                                                      AS range_low,
    max(price_high)                                                     AS range_high,
    sum(quantity * price_low) FILTER (WHERE price_high = price_low AND quantity IS NOT NULL)
        / NULLIF(sum(quantity) FILTER (WHERE price_high = price_low AND quantity IS NOT NULL), 0) AS vwap_single_price_rows,
    sum(quantity)                                                       AS reported_quantity,
    string_agg(DISTINCT form_type, ', ')                                AS form_types,
    string_agg(DISTINCT discloser, '; ')                                AS disclosers_list
FROM mkt_dealing_disclosures
WHERE dealing_date = valuation_date() AND price_unit = currency   -- unit normalised to the holding currency
GROUP BY currency, pdf_description, dealing_date;

-- 3. Evidence assessment for each holding targeted for alternative evidence.
CREATE OR REPLACE VIEW v_alt_price_evidence AS
WITH v AS (
    SELECT * FROM v_independent_valuation
),
t AS (
    SELECT * FROM ref_alt_evidence_targets WHERE role = 'TARGET'
),
sec AS (
    SELECT yahoo_ticker, price_date, close * CASE quote_unit WHEN 'GBp' THEN 0.01 ELSE 1.0 END AS close_local,
           close AS close_quoted, quote_unit, volume, carry_forward_flag, source, url, page_sha256, retrieved_at_utc
    FROM mkt_secondary_prices WHERE price_date = valuation_date()
),
rs AS (SELECT * FROM v_secondary_reliability_summary),
base AS (
    SELECT
        v.holding_id, v.holding_no, v.currency, v.description, v.isin, v.yahoo_ticker,
        CAST(v.quantity AS DOUBLE) AS q, CAST(v.reported_mv_eur AS DOUBLE) AS mv,
        v.reported_mv_eur, v.fund_fx_rate, v.ecb_rate, v.fund_implied_price_local,
        v.price_status AS primary_price_status, v.independent_price_local,
        sec.source AS secondary_source, sec.price_date AS secondary_price_date,
        sec.close_quoted AS secondary_close_quoted, sec.quote_unit AS secondary_quote_unit,
        sec.close_local AS secondary_close_local, sec.volume AS secondary_volume,
        sec.carry_forward_flag AS secondary_carry_forward_flag, sec.url AS secondary_url,
        sec.page_sha256 AS secondary_page_sha256, sec.retrieved_at_utc AS secondary_retrieved_at_utc,
        rs.reliability_conclusion, rs.compared AS reliability_compared, rs.agreed AS reliability_agreed,
        rs.max_abs_diff_bp AS reliability_max_abs_diff_bp,
        ds.disclosures, ds.disclosers, ds.dealing_rows, ds.range_low AS dealing_range_low,
        ds.range_high AS dealing_range_high, ds.vwap_single_price_rows AS dealing_vwap,
        ds.form_types, ds.disclosers_list,
        v.evidence_type AS offer_evidence_type, v.evidence_value AS offer_consideration_local,
        v.alternative_procedure_result AS offer_test_result
    FROM t
    JOIN v ON v.currency = t.currency AND v.description = t.pdf_description
    LEFT JOIN sec ON sec.yahoo_ticker = t.yahoo_ticker
    LEFT JOIN v_dealing_summary ds ON ds.currency = t.currency AND ds.pdf_description = t.pdf_description
    CROSS JOIN rs
),
calc AS (
    SELECT *,
        secondary_close_local / fund_implied_price_local - 1                      AS secondary_rel_diff,
        fund_implied_price_local BETWEEN dealing_range_low * (1 - p('dealing_range_tolerance_rel'))
                                     AND dealing_range_high * (1 + p('dealing_range_tolerance_rel'))
                                                                                    AS implied_within_dealing_range,
        q * (dealing_range_low  - fund_implied_price_local) / fund_fx_rate        AS misstatement_at_range_low_eur,
        q * (dealing_range_high - fund_implied_price_local) / fund_fx_rate        AS misstatement_at_range_high_eur,
        q * secondary_close_local / fund_fx_rate - mv                             AS secondary_price_effect_eur,
        q * secondary_close_local * (1 / ecb_rate - 1 / fund_fx_rate)             AS secondary_fx_effect_eur,
        q * secondary_close_local / ecb_rate                                      AS secondary_independent_mv_eur
    FROM base
)
SELECT
    holding_id, holding_no, currency, description, isin, yahoo_ticker, reported_mv_eur,
    q AS quantity, fund_fx_rate, ecb_rate, fund_implied_price_local, primary_price_status,
    secondary_source, secondary_price_date, secondary_close_quoted, secondary_quote_unit,
    secondary_close_local, secondary_volume, secondary_carry_forward_flag,
    secondary_rel_diff, secondary_rel_diff * 10000 AS secondary_diff_bp,
    reliability_conclusion, reliability_compared, reliability_agreed, reliability_max_abs_diff_bp,
    disclosures, disclosers, dealing_rows, dealing_range_low, dealing_range_high, dealing_vwap,
    implied_within_dealing_range,
    misstatement_at_range_low_eur, misstatement_at_range_high_eur,
    greatest(abs(misstatement_at_range_low_eur), abs(misstatement_at_range_high_eur)) AS max_potential_misstatement_eur,
    secondary_price_effect_eur, secondary_fx_effect_eur, secondary_independent_mv_eur,
    secondary_independent_mv_eur - mv AS secondary_valuation_diff_eur,
    offer_evidence_type, offer_consideration_local, offer_test_result,
    CASE
        WHEN independent_price_local IS NOT NULL THEN 'PRIMARY_SOURCE_AVAILABLE'
        WHEN secondary_close_local IS NULL AND dealing_rows IS NULL THEN 'NO_SECONDARY_EVIDENCE'
        WHEN secondary_close_local IS NULL THEN 'DEALING_RANGE_ONLY'
        WHEN reliability_conclusion <> 'RELIABLE' THEN 'SECONDARY_SOURCE_NOT_RELIABILITY_TESTED'
        WHEN coalesce(secondary_carry_forward_flag, FALSE) THEN 'SECONDARY_PRICE_CARRIED_FORWARD'
        WHEN rel_status(secondary_rel_diff, p('price_agree_rel'), p('price_exception_rel')) = 'AGREED'
             AND coalesce(implied_within_dealing_range, TRUE) THEN 'AGREED_SECONDARY_SOURCE'
        WHEN rel_status(secondary_rel_diff, p('price_agree_rel'), p('price_exception_rel')) IN ('AGREED', 'WITHIN_TOLERANCE')
            THEN 'WITHIN_TOLERANCE_SECONDARY_SOURCE'
        ELSE 'EXCEPTION_SECONDARY_SOURCE'
    END AS secondary_evidence_conclusion,
    form_types, disclosers_list, secondary_url, secondary_page_sha256, secondary_retrieved_at_utc
FROM calc
ORDER BY holding_no;

-- 4. Evidence tier for every holding (coverage statistics).
CREATE OR REPLACE VIEW v_price_evidence AS
SELECT
    v.holding_id, v.holding_no, v.currency, v.description, v.yahoo_ticker,
    CAST(v.reported_mv_eur AS DOUBLE) AS reported_mv_eur,
    v.price_status AS primary_price_status,
    a.secondary_evidence_conclusion,
    CASE
        WHEN v.independent_price_local IS NOT NULL THEN 'PRIMARY'
        WHEN a.secondary_evidence_conclusion IN ('AGREED_SECONDARY_SOURCE', 'WITHIN_TOLERANCE_SECONDARY_SOURCE') THEN 'SECONDARY'
        ELSE 'NONE'
    END AS evidence_tier,
    CASE
        WHEN v.independent_price_local IS NOT NULL THEN v.price_status
        ELSE coalesce(a.secondary_evidence_conclusion, 'NO_SECONDARY_EVIDENCE')
    END AS evidence_result
FROM v_independent_valuation v
LEFT JOIN v_alt_price_evidence a USING (holding_id)
ORDER BY v.holding_no;

CREATE OR REPLACE VIEW v_price_evidence_summary AS
WITH tot AS (SELECT sum(reported_mv_eur) AS mv FROM v_price_evidence)
SELECT
    evidence_tier,
    count(*)                         AS holdings,
    sum(reported_mv_eur)             AS reported_mv_eur,
    sum(reported_mv_eur) / tot.mv    AS share_of_securities
FROM v_price_evidence, tot
GROUP BY evidence_tier, tot.mv
ORDER BY CASE evidence_tier WHEN 'PRIMARY' THEN 1 WHEN 'SECONDARY' THEN 2 ELSE 3 END;
