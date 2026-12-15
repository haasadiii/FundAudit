-- ============================================================================
-- 90 — Consolidated exceptions and open items log
-- ============================================================================
-- Severity is driven by materiality:
--   HIGH   : amount above performance materiality, or a structural failure
--            (control total, unmapped security, unparsed source line)
--   MEDIUM : above clearly-trivial, or unverified but corroborated
--   LOW    : clearly trivial / informational

CREATE OR REPLACE VIEW v_exceptions AS
WITH mat AS (SELECT * FROM v_materiality),
items AS (
    SELECT 'Control totals' AS area, control_id AS ref, description AS item,
           max_abs_diff_eur AS amount_eur, status, 'HIGH' AS severity,
           'Investigate extraction vs. source; control total must agree to the cent' AS action
    FROM v_control_reconciliation WHERE status <> 'PASS'

    UNION ALL
    SELECT 'Casting', check_id, description, difference, status, 'MEDIUM',
           'Re-perform footing; investigate rounding or omitted line'
    FROM v_casting_checks WHERE status <> 'PASS'

    UNION ALL
    SELECT 'Valuation', v.holding_id,
           v.description || ' (' || coalesce(v.yahoo_ticker, 'no ticker') || ')'
               || CASE WHEN v.independent_price_local IS NULL
                       THEN ': no primary-source close; exposure EUR ' || format('{:,.2f}', CAST(v.reported_mv_eur AS DOUBLE))
                            || coalesce('; bounded error EUR ' || format('{:,.2f}', a.max_potential_misstatement_eur), '')
                       ELSE '' END,
           CASE
               WHEN v.independent_price_local IS NULL AND a.secondary_evidence_conclusion = 'AGREED_SECONDARY_SOURCE'
                    THEN a.max_potential_misstatement_eur
               ELSE coalesce(v.valuation_diff_eur, CAST(v.reported_mv_eur AS DOUBLE))
           END,
           v.price_status
               || CASE WHEN v.independent_price_local IS NULL THEN ' (primary source)' ELSE '' END
               || coalesce(' / secondary evidence: ' || a.secondary_evidence_conclusion, '')
               || coalesce(' / offer-price test: ' || v.alternative_procedure_result, ''),
           CASE
               WHEN v.price_status IN ('NOT_VERIFIED', 'UNMAPPED') THEN
                   CASE
                       WHEN a.secondary_evidence_conclusion = 'AGREED_SECONDARY_SOURCE'
                            AND coalesce(a.max_potential_misstatement_eur, 0) <= mat.clearly_trivial_eur THEN 'LOW'
                       WHEN CAST(v.reported_mv_eur AS DOUBLE) > mat.performance_materiality_eur
                            AND coalesce(v.alternative_procedure_result, '') <> 'CORROBORATED' THEN 'HIGH'
                       WHEN CAST(v.reported_mv_eur AS DOUBLE) > mat.clearly_trivial_eur THEN 'MEDIUM'
                       ELSE 'LOW'
                   END
               WHEN abs(v.valuation_diff_eur) > mat.performance_materiality_eur THEN 'HIGH'
               WHEN abs(v.valuation_diff_eur) > mat.clearly_trivial_eur THEN 'MEDIUM'
               ELSE 'LOW'
           END,
           CASE
               WHEN v.price_status = 'NOT_VERIFIED' AND a.secondary_evidence_conclusion = 'AGREED_SECONDARY_SOURCE'
                   THEN 'OPEN: secondary vendor close and valuation-date dealing disclosures agree with the fund price, but they are not a licensed primary source. Confirm the LSE official closing price on Bloomberg or LSEG (docs/beazley_price_investigation.md) and file the export'
               WHEN v.price_status = 'NOT_VERIFIED'
                   THEN 'Obtain exchange closing price for the valuation date from a licensed vendor or the custodian price file; retain alternative-procedure evidence'
               ELSE 'Investigate price source, pricing time and corporate actions'
           END
    FROM v_independent_valuation v
    LEFT JOIN v_alt_price_evidence a USING (holding_id)
    CROSS JOIN mat
    WHERE v.price_status IN ('EXCEPTION', 'NOT_VERIFIED', 'UNMAPPED')

    UNION ALL
    SELECT 'Price evidence', yahoo_ticker,
           'Secondary vendor close disagrees with primary source (' || pdf_description || ')',
           NULL, status, 'LOW', 'Secondary vendor not reliable for this security; do not use as evidence without investigation'
    FROM v_secondary_reliability WHERE status IN ('WITHIN_TOLERANCE', 'EXCEPTION')

    UNION ALL
    SELECT 'Valuation', holding_id,
           description || ': last available price is ' || price_age_days || ' day(s) before valuation date',
           valuation_diff_eur, 'STALE_PRICE', 'LOW',
           'Confirm the security did not trade on the valuation date (holiday / suspension)'
    FROM v_independent_valuation WHERE stale_price_flag

    UNION ALL
    SELECT 'FX', currency, 'Fund closing rate vs ECB reference rate (' || coalesce(currency_name, currency) || ')',
           fx_effect_eur, status,
           CASE WHEN abs(fx_effect_eur) > (SELECT clearly_trivial_eur FROM mat) THEN 'MEDIUM' ELSE 'LOW' END,
           'Obtain the fund''s FX source (e.g. WM/Reuters 16:00 London fix) and recompute'
    FROM v_fx_comparison WHERE status NOT IN ('AGREED', 'WITHIN_TOLERANCE')

    UNION ALL
    SELECT 'Mapping', holding_id, description || ' -> ' || coalesce(yahoo_ticker, '?'),
           NULL, verification_status,
           CASE WHEN verification_status IN ('UNMAPPED', 'AMBIGUOUS', 'INVALID_ISIN', 'CURRENCY_MISMATCH')
                THEN 'HIGH' ELSE 'MEDIUM' END,
           'Manual identifier verification required (document evidence in security master)'
    FROM v_mapping_verification
    WHERE verification_status NOT IN ('VERIFIED', 'VERIFIED_MANUAL', 'NO_SOURCE_PRICE')

    UNION ALL
    SELECT 'Classification', classification || ': ' || bucket, 'Recalculated vs reported % of net assets',
           diff_pct_points, status, 'LOW', 'Review sector / domicile assignment in security master'
    FROM v_classification_recon WHERE status <> 'PASS'

    UNION ALL
    SELECT 'NAV per share', share_class, 'Published NAV per share recalculation (net assets / shares)',
           recalculated_nav_per_share - published_nav_per_share, recalculation_status, 'HIGH',
           'Investigate NAV per share rounding / share register'
    FROM v_nav_per_share WHERE recalculation_status <> 'PASS'

    UNION ALL
    SELECT 'NAV', 'FUND', 'Independent NAV vs reported NAV exceeds tolerance threshold',
           nav_diff_eur, nav_error_threshold_status, 'HIGH',
           'Assess NAV error under CSSF Circular 24/856 and the fund''s tolerance policy'
    FROM v_nav_independent WHERE nav_error_threshold_status <> 'WITHIN_THRESHOLD'

    UNION ALL
    SELECT 'Extraction', region || ' p.' || page || ' line ' || line_no, raw_line,
           NULL, 'UNPARSED_LINE', 'HIGH', 'Extend parser; completeness of extraction not demonstrated'
    FROM pdf_unparsed_lines
)
SELECT row_number() OVER (ORDER BY CASE severity WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END, area, ref) AS exception_no,
       *
FROM items
ORDER BY exception_no;
