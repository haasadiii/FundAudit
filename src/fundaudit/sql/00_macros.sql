-- ============================================================================
-- 00 — Macros: engagement parameters and shared classification logic
-- ============================================================================
-- Parameters (materiality, tolerances, valuation date) live in ref_parameters,
-- loaded from config/fundaudit.toml. Views reference them through macros so no
-- threshold is hard-coded in SQL.

CREATE OR REPLACE MACRO p(n) AS (SELECT value FROM ref_parameters WHERE name = n);

CREATE OR REPLACE MACRO valuation_date() AS (
    SELECT CAST(text_value AS DATE) FROM ref_parameters WHERE name = 'valuation_date'
);

-- Relative-difference classification used for prices and FX rates.
CREATE OR REPLACE MACRO rel_status(x, agree, exc) AS
    CASE
        WHEN x IS NULL THEN 'NOT_VERIFIED'
        WHEN abs(x) <= agree THEN 'AGREED'
        WHEN abs(x) <= exc THEN 'WITHIN_TOLERANCE'
        ELSE 'EXCEPTION'
    END;

-- Absolute check used for footing / reconciliation.
CREATE OR REPLACE MACRO abs_status(d, tol) AS
    CASE WHEN d IS NULL THEN 'NOT_PERFORMED' WHEN abs(d) <= tol THEN 'PASS' ELSE 'FAIL' END;

-- Issuer-name normalisation for automated name matching: strip accents,
-- punctuation, legal forms and share-class words, then collapse whitespace.
CREATE OR REPLACE MACRO norm_name(s) AS
    trim(regexp_replace(
        regexp_replace(
            regexp_replace(
                regexp_replace(lower(strip_accents(coalesce(s, ''))), '[.]', '', 'g'),  -- S.A. -> sa, N.V. -> nv
                '[^a-z0-9 ]', ' ', 'g'),
            '\b(sa|ag|se|nv|plc|spa|ab|as|ltd|inc|reg|bearer|pref|sas|kgaa|co|cie|compagnie|aktiengesellschaft|the|n|l|holding|holdings|group|groep|corp|corporation|company|limited|societe|europeenne|anonyme|en|commandite|par|actions|publ|ord|shs|class|b|a)\b',
            ' ', 'g'),
        '\s+', ' ', 'g'));
