-- ============================================================================
-- 50 — Identifier mapping verification and classification reconciliation
-- ============================================================================

-- Evidence that each analyst mapping (description -> ISIN -> ticker) is right:
--  * exactly one security-master row per holding (completeness / uniqueness)
--  * ISIN check digit valid
--  * Yahoo quote currency consistent with the holding currency (GBp ~ GBP)
--  * issuer-name similarity (Jaro-Winkler on normalised names)
--  * independent valuation-date price agrees with the fund-implied price
CREATE OR REPLACE VIEW v_mapping_verification AS
WITH v AS (SELECT * FROM v_independent_valuation),
hm AS (
    SELECT holding_id, master_match_count, isin_checksum_valid, isin_country, domicile_iso2,
           manual_review_note, quote_currency AS expected_quote_currency
    FROM v_holdings_mapped
),
j AS (
    SELECT
        v.holding_id, v.currency, v.description, v.isin, v.yahoo_ticker, v.exchange_mic, v.mapping_method,
        hm.master_match_count, hm.isin_checksum_valid, hm.isin_country, hm.domicile_iso2,
        hm.isin_country = hm.domicile_iso2                                    AS isin_country_matches_domicile,
        v.fetch_status, v.quote_currency_source, hm.expected_quote_currency,
        v.quote_currency_source = hm.expected_quote_currency
            AND upper(v.quote_currency_source) = v.currency                   AS quote_currency_consistent,
        v.source_long_name,
        norm_name(v.description)                                              AS normalised_report_name,
        norm_name(v.source_long_name)                                         AS normalised_source_name,
        jaro_winkler_similarity(norm_name(v.description), norm_name(v.source_long_name)) AS name_similarity,
        v.price_status, v.price_diff_bp, v.independent_price_local,
        hm.manual_review_note
    FROM v JOIN hm USING (holding_id)
)
SELECT *,
    CASE
        WHEN master_match_count = 0 THEN 'UNMAPPED'
        WHEN master_match_count > 1 THEN 'AMBIGUOUS'
        WHEN NOT isin_checksum_valid THEN 'INVALID_ISIN'
        WHEN fetch_status <> 'OK' OR independent_price_local IS NULL THEN 'NO_SOURCE_PRICE'
        WHEN NOT coalesce(quote_currency_consistent, FALSE) THEN 'CURRENCY_MISMATCH'
        WHEN price_status = 'EXCEPTION' THEN 'REVIEW_REQUIRED'
        WHEN mapping_method = 'ANALYST' AND name_similarity >= p('name_similarity_min') THEN 'VERIFIED'
        WHEN manual_review_note IS NOT NULL THEN 'VERIFIED_MANUAL'
        ELSE 'REVIEW_REQUIRED'
    END AS verification_status
FROM j
ORDER BY holding_id;

-- Recalculate the industrial and geographical classification (p.25) from the
-- holding-level sector / domicile attributes and compare to the report.
CREATE OR REPLACE VIEW v_classification_recon AS
WITH nav AS (
    SELECT CAST(amount_eur AS DOUBLE) AS nav FROM pdf_net_assets WHERE role = 'net_assets'
),
calc AS (
    SELECT 'industrial' AS classification, sector AS bucket, count(*) AS holdings,
           sum(CAST(market_value_eur AS DOUBLE)) AS mv_eur
    FROM v_holdings_mapped GROUP BY sector
    UNION ALL
    SELECT 'geographical', domicile_name, count(*), sum(CAST(market_value_eur AS DOUBLE))
    FROM v_holdings_mapped GROUP BY domicile_name
),
rep AS (
    SELECT classification, bucket, CAST(pct_net_assets AS DOUBLE) AS reported_pct, page
    FROM pdf_classification WHERE bucket <> 'Total'
)
SELECT
    coalesce(r.classification, c.classification)       AS classification,
    coalesce(r.bucket, c.bucket)                       AS bucket,
    r.reported_pct,
    c.mv_eur / nav.nav * 100                           AS recalculated_pct,
    c.mv_eur / nav.nav * 100 - r.reported_pct          AS diff_pct_points,
    c.holdings,
    c.mv_eur,
    CASE
        WHEN r.bucket IS NULL THEN 'MISSING_IN_REPORT'
        WHEN c.bucket IS NULL THEN 'MISSING_IN_MAPPING'
        WHEN abs(c.mv_eur / nav.nav * 100 - r.reported_pct) <= p('classification_abs_pct') THEN 'PASS'
        ELSE 'FAIL'
    END                                                AS status,
    'p.' || coalesce(r.page, 25)                       AS source_ref
FROM rep r
FULL OUTER JOIN calc c ON r.classification = c.classification AND r.bucket = c.bucket
CROSS JOIN nav
ORDER BY classification DESC, reported_pct DESC NULLS LAST;
