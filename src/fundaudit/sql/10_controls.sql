-- ============================================================================
-- 10 — Materiality, control-total reconciliation and casting / cross-casting
-- ============================================================================

-- Materiality derived from the extracted NAV and configured percentages.
CREATE OR REPLACE VIEW v_materiality AS
SELECT
    CAST(amount_eur AS DOUBLE)                                                          AS benchmark_nav_eur,
    p('materiality_overall_pct')                                                        AS overall_pct,
    CAST(amount_eur AS DOUBLE) * p('materiality_overall_pct')                           AS overall_materiality_eur,
    CAST(amount_eur AS DOUBLE) * p('materiality_overall_pct') * p('materiality_performance_pct') AS performance_materiality_eur,
    CAST(amount_eur AS DOUBLE) * p('materiality_overall_pct') * p('materiality_trivial_pct')     AS clearly_trivial_eur
FROM pdf_net_assets
WHERE role = 'net_assets';

-- ----------------------------------------------------------------------------
-- Control totals: each engagement target is compared to (a) the statement of
-- net assets, (b) the schedule of investments and (c) an independent
-- recomputation from the extracted line items. All in exact DECIMAL.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_control_reconciliation AS
WITH sona AS (
    SELECT
        max(amount_eur) FILTER (WHERE line_item = 'Securities portfolio at market value') AS securities_mv,
        max(amount_eur) FILTER (WHERE line_item = 'Cash at banks')                        AS cash,
        sum(amount_eur) FILTER (WHERE role = 'asset_item'
                                  AND line_item NOT IN ('Securities portfolio at market value', 'Cash at banks')) AS other_assets,
        max(amount_eur) FILTER (WHERE role = 'total_liabilities')                         AS total_liabilities,
        max(amount_eur) FILTER (WHERE role = 'net_assets')                                AS net_assets
    FROM pdf_net_assets
),
soi AS (
    SELECT
        max(market_value_eur) FILTER (WHERE line_item = 'Total investments in securities') AS securities_mv,
        max(cost_eur)         FILTER (WHERE line_item = 'Total investments in securities') AS securities_cost,
        max(market_value_eur) FILTER (WHERE line_item = 'Cash at banks')                   AS cash,
        max(market_value_eur) FILTER (WHERE line_item = 'Other net assets/(liabilities)')  AS other_net,
        max(market_value_eur) FILTER (WHERE line_item = 'Total')                           AS total
    FROM pdf_portfolio_totals
),
holdings AS (
    SELECT sum(market_value_eur) AS mv, sum(cost_eur) AS cost, count(*) AS n FROM pdf_holdings
),
rows AS (
    SELECT 'CT1' AS control_id, 'securities_market_value' AS control_key,
           'Securities portfolio at market value' AS description,
           sona.securities_mv AS statement_of_net_assets_eur, soi.securities_mv AS schedule_of_investments_eur,
           holdings.mv AS recomputed_eur,
           'Sum of ' || holdings.n || ' extracted holdings (p.23-24)' AS recomputation_basis
    FROM sona, soi, holdings
    UNION ALL
    SELECT 'CT2', 'securities_acquisition_cost', 'Securities acquisition cost',
           NULL, soi.securities_cost, holdings.cost, 'Sum of holding acquisition cost (p.23-24)'
    FROM soi, holdings
    UNION ALL
    SELECT 'CT3', 'cash_at_banks', 'Cash at banks',
           sona.cash, soi.cash, NULL, 'Not recomputable from the report (requires bank confirmation)'
    FROM sona, soi
    UNION ALL
    SELECT 'CT4', 'other_net_assets', 'Other net assets/(liabilities)',
           NULL, soi.other_net, sona.other_assets - sona.total_liabilities,
           'Receivables (excl. securities & cash) less total liabilities (p.20)'
    FROM sona, soi
    UNION ALL
    SELECT 'CT5', 'total_net_assets', 'Total net assets',
           sona.net_assets, soi.total, holdings.mv + sona.cash + (sona.other_assets - sona.total_liabilities),
           'Holdings + cash + recomputed other net assets'
    FROM sona, soi, holdings
)
SELECT
    r.control_id,
    r.description,
    c.expected_eur                                                     AS control_total_eur,
    r.statement_of_net_assets_eur,
    r.schedule_of_investments_eur,
    r.recomputed_eur,
    r.recomputation_basis,
    r.statement_of_net_assets_eur - c.expected_eur                     AS diff_statement_eur,
    r.schedule_of_investments_eur - c.expected_eur                     AS diff_schedule_eur,
    r.recomputed_eur - c.expected_eur                                  AS diff_recomputed_eur,
    greatest(coalesce(abs(r.statement_of_net_assets_eur - c.expected_eur), 0),
             coalesce(abs(r.schedule_of_investments_eur - c.expected_eur), 0),
             coalesce(abs(r.recomputed_eur - c.expected_eur), 0))      AS max_abs_diff_eur,
    CASE
        WHEN greatest(coalesce(abs(r.statement_of_net_assets_eur - c.expected_eur), 0),
                      coalesce(abs(r.schedule_of_investments_eur - c.expected_eur), 0),
                      coalesce(abs(r.recomputed_eur - c.expected_eur), 0)) <= p('control_total_abs_eur')
        THEN 'PASS' ELSE 'FAIL'
    END                                                                AS status
FROM rows r
JOIN ref_control_totals c ON c.control_key = r.control_key
ORDER BY r.control_id;

-- Per-holding recalculation of the '% of total net assets' column.
CREATE OR REPLACE VIEW v_pct_nav_recalc AS
WITH nav AS (SELECT CAST(amount_eur AS DOUBLE) AS nav FROM pdf_net_assets WHERE role = 'net_assets')
SELECT
    h.holding_id, h.description,
    CAST(h.pct_net_assets AS DOUBLE)                                    AS printed_pct,
    CAST(h.market_value_eur AS DOUBLE) / nav.nav * 100                  AS recalculated_pct,
    CAST(h.market_value_eur AS DOUBLE) / nav.nav * 100 - CAST(h.pct_net_assets AS DOUBLE) AS deviation_pct_points,
    abs(CAST(h.market_value_eur AS DOUBLE) / nav.nav * 100 - CAST(h.pct_net_assets AS DOUBLE)) <= p('pct_nav_rounding') + 1e-9  AS within_half_unit,
    abs(CAST(h.market_value_eur AS DOUBLE) / nav.nav * 100 - CAST(h.pct_net_assets AS DOUBLE)) <= p('pct_nav_tolerance') + 1e-9 AS within_one_unit,
    h.page, h.line_no
FROM pdf_holdings h CROSS JOIN nav
ORDER BY abs(CAST(h.market_value_eur AS DOUBLE) / nav.nav * 100 - CAST(h.pct_net_assets AS DOUBLE)) DESC;

-- ----------------------------------------------------------------------------
-- Casting (footing) and cross-casting between statements.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_casting_checks AS
WITH sona AS (
    SELECT
        sum(amount_eur) FILTER (WHERE role = 'asset_item')        AS sum_assets,
        max(amount_eur) FILTER (WHERE role = 'total_assets')      AS total_assets,
        sum(amount_eur) FILTER (WHERE role = 'liability_item')    AS sum_liabilities,
        max(amount_eur) FILTER (WHERE role = 'total_liabilities') AS total_liabilities,
        max(amount_eur) FILTER (WHERE role = 'net_assets')        AS net_assets,
        max(amount_eur) FILTER (WHERE role = 'class_total')       AS class_total_line
    FROM pdf_net_assets
),
ops AS (
    SELECT
        sum(amount_eur) FILTER (WHERE role = 'income_item')     AS sum_income,
        max(amount_eur) FILTER (WHERE role = 'total_income')    AS total_income,
        sum(amount_eur) FILTER (WHERE role = 'expense_item')    AS sum_expenses,
        max(amount_eur) FILTER (WHERE role = 'total_expenses')  AS total_expenses,
        max(amount_eur) FILTER (WHERE line_item = 'Net investment income') AS nii,
        sum(amount_eur) FILTER (WHERE role = 'realised_item')   AS sum_realised,
        max(amount_eur) FILTER (WHERE line_item = 'Realised result') AS realised_result,
        sum(amount_eur) FILTER (WHERE role = 'unrealised_item') AS sum_unrealised,
        max(amount_eur) FILTER (WHERE line_item = 'Result of operations') AS result_ops,
        max(amount_eur) FILTER (WHERE line_item = 'Subscriptions') AS subs,
        max(amount_eur) FILTER (WHERE line_item = 'Redemptions') AS reds,
        max(amount_eur) FILTER (WHERE line_item = 'Total changes in net assets') AS total_changes,
        max(amount_eur) FILTER (WHERE line_item = 'Total net assets at the beginning of the year') AS opening,
        max(amount_eur) FILTER (WHERE line_item = 'Total net assets at the end of the year') AS closing
    FROM pdf_operations
),
stats AS (
    SELECT
        max(total_net_assets) FILTER (WHERE as_of = valuation_date()) AS tna_current,
        max(total_net_assets) FILTER (WHERE as_of < valuation_date()) AS tna_prior
    FROM pdf_tna_history
),
soi AS (
    SELECT
        max(market_value_eur) FILTER (WHERE line_item = 'Total investments in securities') AS inv,
        max(pct_net_assets)   FILTER (WHERE line_item = 'Total investments in securities') AS inv_pct,
        max(market_value_eur) FILTER (WHERE line_item = 'Cash at banks') AS cash,
        max(pct_net_assets)   FILTER (WHERE line_item = 'Cash at banks') AS cash_pct,
        max(market_value_eur) FILTER (WHERE line_item = 'Other net assets/(liabilities)') AS other,
        max(pct_net_assets)   FILTER (WHERE line_item = 'Other net assets/(liabilities)') AS other_pct,
        max(market_value_eur) FILTER (WHERE line_item = 'Total') AS total,
        max(pct_net_assets)   FILTER (WHERE line_item = 'Total') AS total_pct
    FROM pdf_portfolio_totals
),
h AS (
    SELECT sum(pct_net_assets) AS sum_pct, count(*) AS n FROM pdf_holdings
),
pct_recalc AS (
    SELECT count(*) FILTER (WHERE NOT within_one_unit) AS breaches FROM v_pct_nav_recalc
),
checks AS (
    SELECT 'C01' id, 'Statement of net assets' area, 'Sum of asset lines = Total assets' description,
           CAST(sum_assets AS DOUBLE) lhs, CAST(total_assets AS DOUBLE) rhs, p('casting_abs_eur') tol, 'p.20' ref FROM sona
    UNION ALL SELECT 'C02', 'Statement of net assets', 'Sum of liability lines = Total liabilities',
           sum_liabilities, total_liabilities, p('casting_abs_eur'), 'p.20' FROM sona
    UNION ALL SELECT 'C03', 'Statement of net assets', 'Total assets - Total liabilities = Net assets',
           total_assets - total_liabilities, net_assets, p('casting_abs_eur'), 'p.20' FROM sona
    UNION ALL SELECT 'C04', 'Statement of net assets', 'Sum of share class net assets = Net assets',
           (SELECT sum(net_assets_eur) FROM pdf_share_classes), net_assets, p('casting_abs_eur'), 'p.20' FROM sona
    UNION ALL SELECT 'C05', 'Statement of net assets', 'Share class breakdown total line = Net assets',
           class_total_line, net_assets, p('casting_abs_eur'), 'p.20' FROM sona
    UNION ALL SELECT 'C06', 'Statement of operations', 'Sum of income lines = Total income',
           sum_income, total_income, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C07', 'Statement of operations', 'Sum of expense lines = Total expenses',
           sum_expenses, total_expenses, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C08', 'Statement of operations', 'Total income - Total expenses = Net investment income',
           total_income - total_expenses, nii, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C09', 'Statement of operations', 'NII + net realised gains/(losses) = Realised result',
           nii + sum_realised, realised_result, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C10', 'Statement of operations', 'Realised result + unrealised variation = Result of operations',
           realised_result + sum_unrealised, result_ops, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C11', 'Statement of operations', 'Result + subscriptions + redemptions = Total changes in net assets',
           result_ops + subs + reds, total_changes, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C12', 'Statement of operations', 'Opening NAV + total changes = Closing NAV (roll-forward)',
           opening + total_changes, closing, p('casting_abs_eur'), 'p.21' FROM ops
    UNION ALL SELECT 'C13', 'Cross-cast', 'Closing NAV (operations) = Net assets (statement of net assets)',
           ops.closing, sona.net_assets, p('casting_abs_eur'), 'p.20-21' FROM ops, sona
    UNION ALL SELECT 'C14', 'Cross-cast', 'TNA 30.06.2026 (statistics) = Net assets (statement of net assets)',
           stats.tna_current, sona.net_assets, p('casting_abs_eur'), 'p.20, 22' FROM stats, sona
    UNION ALL SELECT 'C15', 'Cross-cast', 'TNA prior year-end (statistics) = Opening NAV (operations)',
           stats.tna_prior, ops.opening, p('casting_abs_eur'), 'p.21-22' FROM stats, ops
    UNION ALL SELECT 'C16', 'Schedule of investments', 'Investments + cash + other net assets = Total',
           inv + cash + other, total, p('casting_abs_eur'), 'p.24' FROM soi
    UNION ALL SELECT 'C17', 'Schedule of investments', 'Percentages of total net assets foot to 100.00%',
           inv_pct + cash_pct + other_pct, total_pct, 0.015, 'p.24' FROM soi
    UNION ALL SELECT 'C18', 'Schedule of investments', 'Sum of holding % = Total investments %',
           h.sum_pct, soi.inv_pct, h.n * p('pct_nav_rounding'), 'p.23-24' FROM h, soi
    UNION ALL SELECT 'C19', 'Schedule of investments', 'Holdings whose printed % of NAV differs from MV / NAV by more than one printed unit',
           pct_recalc.breaches, 0, 0, 'p.23-24' FROM pct_recalc
    UNION ALL SELECT 'C20', 'Cross-cast', 'Schedule total = Net assets (statement of net assets)',
           soi.total, sona.net_assets, p('casting_abs_eur'), 'p.20, 24' FROM soi, sona
    UNION ALL
    SELECT 'C21-' || s.currency, 'Schedule of investments',
           'Currency sub-total ' || s.currency || ' (market value) = sum of holdings',
           CAST(sum(h.market_value_eur) AS DOUBLE), CAST(any_value(s.market_value_eur) AS DOUBLE), p('casting_abs_eur'), 'p.' || any_value(s.page)
    FROM pdf_currency_subtotals s JOIN pdf_holdings h USING (currency) GROUP BY s.currency
    UNION ALL
    SELECT 'C22-' || s.currency, 'Schedule of investments',
           'Currency sub-total ' || s.currency || ' (cost) = sum of holdings',
           CAST(sum(h.cost_eur) AS DOUBLE), CAST(any_value(s.cost_eur) AS DOUBLE), p('casting_abs_eur'), 'p.' || any_value(s.page)
    FROM pdf_currency_subtotals s JOIN pdf_holdings h USING (currency) GROUP BY s.currency
    UNION ALL
    SELECT 'C23-' || m.share_class, 'Shares in issue',
           'Shares ' || m.share_class || ': opening + issued + redeemed = closing',
           CAST(opening_shares + issued_shares + redeemed_shares AS DOUBLE), CAST(closing_shares AS DOUBLE), 0.00005, 'p.22'
    FROM pdf_share_movements m
    UNION ALL
    SELECT 'C24-' || m.share_class, 'Cross-cast',
           'Shares ' || m.share_class || ': closing (statistics) = outstanding (statement of net assets)',
           CAST(m.closing_shares AS DOUBLE), CAST(c.shares_outstanding AS DOUBLE), 0.00005, 'p.20, 22'
    FROM pdf_share_movements m JOIN pdf_share_classes c USING (share_class)
    UNION ALL
    SELECT 'C25-' || n.share_class, 'Cross-cast',
           'NAV per share ' || n.share_class || ' (statistics) = statement of net assets',
           CAST(n.nav_per_share AS DOUBLE), CAST(c.nav_per_share AS DOUBLE), 0.000001, 'p.20, 22'
    FROM pdf_nav_history n JOIN pdf_share_classes c USING (share_class)
    WHERE n.as_of = valuation_date()
    UNION ALL
    SELECT 'C26-' || classification, 'Classification',
           upper(left(classification, 1)) || substr(classification, 2) || ' classification buckets foot to printed total',
           sum(pct_net_assets) FILTER (WHERE bucket <> 'Total'), max(pct_net_assets) FILTER (WHERE bucket = 'Total'),
           0.015, 'p.25'
    FROM pdf_classification GROUP BY classification
    UNION ALL
    SELECT 'C27-' || classification, 'Cross-cast',
           upper(left(classification, 1)) || substr(classification, 2) || ' classification total = investments % of NAV',
           max(pct_net_assets) FILTER (WHERE bucket = 'Total'), (SELECT inv_pct FROM soi), 0.000001, 'p.24-25'
    FROM pdf_classification GROUP BY classification
)
SELECT id AS check_id, area, description,
       CAST(lhs AS DOUBLE) AS computed, CAST(rhs AS DOUBLE) AS reported,
       CAST(lhs AS DOUBLE) - CAST(rhs AS DOUBLE) AS difference, tol AS tolerance,
       abs_status(CAST(lhs AS DOUBLE) - CAST(rhs AS DOUBLE), tol + 1e-9) AS status, ref AS source_ref
FROM checks
ORDER BY check_id;
