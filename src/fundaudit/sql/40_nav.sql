-- ============================================================================
-- 40 — NAV recalculation: fund level and per share class
-- ============================================================================
-- Independent NAV = independent MV of verified holdings
--                 + reported MV of holdings that could not be priced independently
--                 + cash at banks + other net assets/(liabilities)
-- Cash and other net assets are taken as reported (they require bank / broker
-- confirmations and cut-off testing, which are outside a market-data re-performance).

CREATE OR REPLACE VIEW v_nav_independent AS
WITH rep AS (
    SELECT
        CAST(max(amount_eur) FILTER (WHERE role = 'net_assets') AS DOUBLE)                AS reported_nav,
        CAST(max(amount_eur) FILTER (WHERE line_item = 'Cash at banks') AS DOUBLE)       AS cash,
        CAST(sum(amount_eur) FILTER (WHERE role = 'asset_item'
              AND line_item NOT IN ('Securities portfolio at market value', 'Cash at banks'))
             - max(amount_eur) FILTER (WHERE role = 'total_liabilities') AS DOUBLE)      AS other_net
    FROM pdf_net_assets
),
val AS (
    SELECT
        sum(CAST(reported_mv_eur AS DOUBLE))                                               AS reported_mv,
        sum(coalesce(independent_mv_eur, CAST(reported_mv_eur AS DOUBLE)))                 AS independent_mv,
        sum(CASE WHEN independent_mv_eur IS NULL THEN CAST(reported_mv_eur AS DOUBLE) ELSE 0 END) AS unverified_mv,
        count(*) FILTER (WHERE independent_mv_eur IS NULL)                                 AS unverified_holdings,
        coalesce(sum(price_effect_eur), 0)                                                 AS price_effect,
        coalesce(sum(fx_effect_eur), 0)                                                    AS fx_effect
    FROM v_independent_valuation
),
mat AS (SELECT * FROM v_materiality)
SELECT
    rep.reported_nav                                        AS reported_nav_eur,
    val.reported_mv                                         AS reported_securities_eur,
    val.independent_mv                                      AS independent_securities_eur,
    rep.cash                                                AS cash_eur,
    rep.other_net                                           AS other_net_assets_eur,
    val.independent_mv + rep.cash + rep.other_net           AS independent_nav_eur,
    val.independent_mv + rep.cash + rep.other_net - rep.reported_nav AS nav_diff_eur,
    (val.independent_mv + rep.cash + rep.other_net) / rep.reported_nav - 1 AS nav_rel_diff,
    val.price_effect                                        AS price_effect_eur,
    val.fx_effect                                           AS fx_effect_eur,
    val.unverified_mv                                       AS unverified_securities_eur,
    val.unverified_holdings,
    val.unverified_mv / rep.reported_nav                    AS unverified_pct_nav,
    mat.overall_materiality_eur,
    mat.performance_materiality_eur,
    mat.clearly_trivial_eur,
    p('nav_error_threshold_rel')                            AS nav_error_threshold_rel,
    CASE
        WHEN abs(val.independent_mv + rep.cash + rep.other_net - rep.reported_nav) <= mat.clearly_trivial_eur THEN 'CLEARLY_TRIVIAL'
        WHEN abs(val.independent_mv + rep.cash + rep.other_net - rep.reported_nav) <= mat.performance_materiality_eur THEN 'BELOW_PERFORMANCE_MATERIALITY'
        WHEN abs(val.independent_mv + rep.cash + rep.other_net - rep.reported_nav) <= mat.overall_materiality_eur THEN 'BELOW_OVERALL_MATERIALITY'
        ELSE 'MATERIAL'
    END                                                     AS materiality_assessment,
    CASE
        WHEN abs(val.price_effect) <= mat.clearly_trivial_eur THEN 'CLEARLY_TRIVIAL'
        WHEN abs(val.price_effect) <= mat.performance_materiality_eur THEN 'BELOW_PERFORMANCE_MATERIALITY'
        ELSE 'ABOVE_PERFORMANCE_MATERIALITY'
    END                                                     AS pricing_difference_assessment,
    CASE
        WHEN val.unverified_mv <= mat.performance_materiality_eur THEN 'BELOW_PERFORMANCE_MATERIALITY'
        ELSE 'ABOVE_PERFORMANCE_MATERIALITY'
    END                                                     AS unverified_exposure_assessment,
    CASE
        WHEN abs((val.independent_mv + rep.cash + rep.other_net) / rep.reported_nav - 1) <= p('nav_error_threshold_rel')
        THEN 'WITHIN_THRESHOLD' ELSE 'BREACH'
    END                                                     AS nav_error_threshold_status
FROM rep, val, mat;

CREATE OR REPLACE VIEW v_nav_per_share AS
WITH n AS (SELECT * FROM v_nav_independent),
tot AS (SELECT CAST(sum(net_assets_eur) AS DOUBLE) AS total FROM pdf_share_classes),
prior AS (SELECT share_class, CAST(nav_per_share AS DOUBLE) AS navps_prior FROM pdf_nav_history WHERE as_of < valuation_date())
SELECT
    c.share_class,
    c.currency,
    CAST(c.shares_outstanding AS DOUBLE)                                            AS shares_outstanding,
    CAST(c.net_assets_eur AS DOUBLE)                                                AS class_net_assets_eur,
    CAST(c.nav_per_share AS DOUBLE)                                                 AS published_nav_per_share,
    CAST(c.net_assets_eur AS DOUBLE) / CAST(c.shares_outstanding AS DOUBLE)          AS recalculated_nav_per_share,
    round(CAST(c.net_assets_eur AS DOUBLE) / CAST(c.shares_outstanding AS DOUBLE), 2) AS recalculated_nav_per_share_2dp,
    CASE WHEN round(CAST(c.net_assets_eur AS DOUBLE) / CAST(c.shares_outstanding AS DOUBLE), 2) = CAST(c.nav_per_share AS DOUBLE)
         THEN 'PASS' ELSE 'FAIL' END                                                 AS recalculation_status,
    CAST(c.net_assets_eur AS DOUBLE) / tot.total                                    AS class_weight,
    n.nav_diff_eur * CAST(c.net_assets_eur AS DOUBLE) / tot.total                   AS allocated_nav_diff_eur,
    (CAST(c.net_assets_eur AS DOUBLE) + n.nav_diff_eur * CAST(c.net_assets_eur AS DOUBLE) / tot.total)
        / CAST(c.shares_outstanding AS DOUBLE)                                      AS independent_nav_per_share,
    (CAST(c.net_assets_eur AS DOUBLE) + n.nav_diff_eur * CAST(c.net_assets_eur AS DOUBLE) / tot.total)
        / CAST(c.shares_outstanding AS DOUBLE) / CAST(c.nav_per_share AS DOUBLE) - 1 AS navps_rel_diff,
    CASE WHEN abs((CAST(c.net_assets_eur AS DOUBLE) + n.nav_diff_eur * CAST(c.net_assets_eur AS DOUBLE) / tot.total)
                  / CAST(c.shares_outstanding AS DOUBLE) / CAST(c.nav_per_share AS DOUBLE) - 1) <= p('nav_error_threshold_rel')
         THEN 'WITHIN_THRESHOLD' ELSE 'BREACH' END                                   AS nav_error_threshold_status,
    pr.navps_prior                                                                  AS nav_per_share_prior_year,
    CAST(c.nav_per_share AS DOUBLE) / pr.navps_prior - 1                            AS nav_return_1y
FROM pdf_share_classes c
CROSS JOIN n
CROSS JOIN tot
LEFT JOIN prior pr USING (share_class)
ORDER BY c.share_class;

-- NAV evidence bridge: from the reported NAV to the independent NAV on primary
-- evidence (unchanged baseline above), then the effect of the secondary price
-- evidence on holdings that have no primary-source close. The baseline
-- independent NAV is NOT replaced: secondary evidence is shown as a separate,
-- clearly labelled step, together with the range of possible misstatement
-- implied by the prices actually traded on the valuation date.
CREATE OR REPLACE VIEW v_nav_evidence_bridge AS
WITH n AS (SELECT * FROM v_nav_independent),
mat AS (SELECT * FROM v_materiality),
a AS (
    SELECT
        count(*)                                           AS sec_holdings,
        coalesce(sum(secondary_price_effect_eur), 0)       AS sec_price,
        coalesce(sum(secondary_fx_effect_eur), 0)          AS sec_fx,
        coalesce(sum(CAST(reported_mv_eur AS DOUBLE)), 0)  AS sec_mv,
        sum(misstatement_at_range_low_eur)                 AS rng_low,
        sum(misstatement_at_range_high_eur)                AS rng_high
    FROM v_alt_price_evidence
    WHERE secondary_evidence_conclusion IN ('AGREED_SECONDARY_SOURCE', 'WITHIN_TOLERANCE_SECONDARY_SOURCE')
),
primary_count AS (SELECT count(*) AS k FROM v_independent_valuation WHERE independent_price_local IS NOT NULL),
rows AS (
    SELECT 1 AS step, 'Reported NAV (audited annual report, statement of net assets)' AS line_item,
           NULL::DOUBLE AS amount_eur, n.reported_nav_eur AS nav_eur, NULL::DOUBLE AS range_low_eur, NULL::DOUBLE AS range_high_eur,
           NULL AS assessment, 'PDF p.20' AS evidence
    FROM n
    UNION ALL
    SELECT 2, 'Price effect: ' || k || ' holdings re-priced at primary-source closes (fund FX rates)',
           n.price_effect_eur, NULL, NULL, NULL, NULL, 'Yahoo Finance unadjusted Close, 30-Jun-2026'
    FROM n, primary_count
    UNION ALL
    SELECT 3, 'FX effect: ECB reference rates instead of fund closing rates (primary-priced holdings)',
           n.fx_effect_eur, NULL, NULL, NULL, NULL, 'ECB EXR 30-Jun-2026 vs note 2 k)'
    FROM n
    UNION ALL
    SELECT 4, 'Independent NAV: primary evidence (holdings without primary close at reported value)',
           NULL, n.independent_nav_eur, NULL, NULL, n.materiality_assessment, 'v_nav_independent (baseline)'
    FROM n
    UNION ALL
    SELECT 5, 'Price effect: ' || a.sec_holdings || ' holding(s) at secondary-source close (fund FX rates)',
           a.sec_price, NULL, NULL, NULL, NULL, 'Secondary vendor, reliability-tested; Form 8 dealing range'
    FROM a
    UNION ALL
    SELECT 6, 'FX effect on secondary-evidence holding(s): ECB vs fund rate', a.sec_fx, NULL, NULL, NULL, NULL, 'ECB EXR'
    FROM a
    UNION ALL
    SELECT 7, 'Independent NAV: including secondary evidence',
           NULL, n.independent_nav_eur + a.sec_price + a.sec_fx, NULL, NULL,
           CASE
               WHEN abs(n.nav_diff_eur + a.sec_price + a.sec_fx) <= mat.clearly_trivial_eur THEN 'CLEARLY_TRIVIAL'
               WHEN abs(n.nav_diff_eur + a.sec_price + a.sec_fx) <= mat.performance_materiality_eur THEN 'BELOW_PERFORMANCE_MATERIALITY'
               WHEN abs(n.nav_diff_eur + a.sec_price + a.sec_fx) <= mat.overall_materiality_eur THEN 'BELOW_OVERALL_MATERIALITY'
               ELSE 'MATERIAL'
           END, 'Supplementary; does not replace step 4'
    FROM n, a, mat
    UNION ALL
    SELECT 8, 'Residual securities with no independent price evidence',
           n.unverified_securities_eur - a.sec_mv, NULL, NULL, NULL,
           CASE WHEN n.unverified_securities_eur - a.sec_mv <= mat.performance_materiality_eur
                THEN 'BELOW_PERFORMANCE_MATERIALITY' ELSE 'ABOVE_PERFORMANCE_MATERIALITY' END, NULL
    FROM n, a, mat
    UNION ALL
    SELECT 9, 'Possible misstatement on secondary-evidence holding(s): fund price vs lowest / highest price traded on the valuation date',
           NULL, NULL, a.rng_low, a.rng_high,
           CASE WHEN greatest(abs(coalesce(a.rng_low, 0)), abs(coalesce(a.rng_high, 0))) <= mat.clearly_trivial_eur
                THEN 'CLEARLY_TRIVIAL' ELSE 'ABOVE_CLEARLY_TRIVIAL' END,
           'Takeover Code Form 8 disclosures (RNS), dealing date 30-Jun-2026'
    FROM a, mat
)
SELECT * FROM rows ORDER BY step;
