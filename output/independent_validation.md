# FundAudit — Independent Methodology Validation

**Fund:** LUXFUNDS - EQUITY EUROPE · **Valuation date:** 30 June 2026 · **Run:** `20261215T094631Z` · **Generated:** 2026-12-15 09:46 UTC

Every key calculation of the SQL audit procedures is re-performed a second time in plain Python (`decimal` arithmetic, `pandas`) from the raw inputs on disk — without DuckDB and without re-using any SQL helper — and reconciled to the SQL results. A disagreement surfaces as a failed check instead of being reproduced by shared code.

**Result:** ✅ PASS 42 · ⚠️ WARN 1 (of 43 checks)

## Portfolio completeness

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| COMP-01 | Every extracted holding is mapped once and valued once | Count PDF holdings, security-master matches (unique key currency+description) and SQL valuation rows | 71 = 71 = 71 | 71 holdings, 71 mapped, 71 valued, 0 duplicate master keys | ✅ PASS |
| COMP-02 | Holdings foot to the printed total and the independent control totals | Decimal sum of 71 holding lines vs 'Total investments in securities' (p.24) and the engagement control totals | MV 322,492,819.90 / cost 294,356,357.08 | MV 322,492,819.90 (printed 322,492,819.90) / cost 294,356,357.08 (printed 294,356,357.08) | ✅ PASS |
| COMP-03 | Currency blocks foot to their printed subtotals | Re-foot each currency block (MV, cost, line count) against its subtotal line | all differences 0.00 | CHF: MV 0.00, cost 0.00; EUR: MV 0.00, cost 0.00; GBP: MV 0.00, cost 0.00 | ✅ PASS |
| COMP-04 | No line on the investment pages was left unexplained | Unparsed-line log of the extractor must be empty; investment pages located by header | 0 unparsed; pages [23, 24] | 0 unparsed; pages [23, 24] | ✅ PASS |
| COMP-06 | Independent re-extraction of holdings from the PDF | Second extractor based on word coordinates (not text lines/regex grammar of the production parser) | 71 holdings, MV 322,492,819.90 | 71 holdings, MV 322,492,819.90 | ✅ PASS |
| COMP-05 | Statement of net assets casts and agrees to share-class net assets | Σ asset lines − Σ liability lines = net assets = Σ share-class net assets | 334,577,833.77 | assets − liabilities 334,577,833.77; share classes 334,577,833.77 | ✅ PASS |

## Portfolio valuation

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| VAL-01 | Fund-implied prices re-derived from quantity, market value and fund FX rate | p_fund = MV_EUR × fund FX / quantity, per holding; compare to SQL | max relative difference < 1e-9 | 70 holdings, max relative difference 2.90e-16 | ✅ PASS |
| VAL-02 | Independent market values re-performed from raw market data | MV = quantity × (unadjusted close × post-valuation split factor × unit multiplier) / ECB rate; compare to SQL | max \|difference\| < EUR 0.01 | 70 holdings, max \|difference\| EUR 0.000000 | ✅ PASS |
| VAL-03 | Price-test conclusions re-derived independently | \|p_ind / p_fund − 1\| ≤ 0.10% AGREED, ≤ 0.50% WITHIN_TOLERANCE | same status as SQL for every holding | {'AGREED': 70, 'NOT_VERIFIED': 1}; 0 mismatches | ✅ PASS |

## Price/FX decomposition

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| VAL-04 | Valuation difference splits exactly into a price and an FX effect | price = q(p − p_fund)/f; FX = q·p(1/e − 1/f); check price + FX = total per holding and totals vs SQL | residual 0; totals agree to EUR 0.01 | max residual EUR 5.49e-21; price 3.39, FX -48,572.20, total -48,568.81 | ✅ PASS |
| VAL-05 | Path dependence of the decomposition is immaterial | Interaction term q(p − p_fund)(1/e − 1/f) = difference between 'price first' and 'FX first' orderings | < clearly trivial (EUR 83,644.46) | EUR -0.0007 | ✅ PASS |

## NAV reconciliation

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| NAV-01 | Reported NAV re-cast from its components | Securities + cash + (other assets − liabilities) = NAV; other net assets vs control total | NAV 334,577,833.77; other -7,834,432.66 | 334,577,833.77; other -7,834,432.66 | ✅ PASS |
| NAV-02 | Independent NAV re-performed | Σ independent MV (primary-priced) + Σ reported MV (no primary price) + cash + other net assets; compare to SQL | SQL 334,529,264.96 | 334,529,264.96 (difference to reported -48,568.81, -0.0145%) | ✅ PASS |
| NAV-03 | NAV difference assessed against the NAV-error threshold | CSSF Circular 24/856 tolerance (UCITS equity: 0.5%–1% of NAV; 0.5% applied) | \|difference\| ≤ 0.50% | -0.0145% → WITHIN_THRESHOLD | ✅ PASS |
| NAV-04 | NAV per share recalculated for each share class | Class net assets / shares outstanding, rounded half-up to 2 dp | equal to published NAV per share | A: 216.97 vs 216.97; M: 154.32 vs 154.32 | ✅ PASS |
| NAV-05 | NAV bridge step including secondary price evidence re-performed | Baseline independent NAV + Σ (q × secondary close / ECB rate − reported MV) for secondary-evidence holdings | SQL 334,527,589.14 | 334,527,589.14 (secondary step -1,675.82) | ✅ PASS |

## Valuation date alignment

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| PRC-01 | Every primary price is the close of the valuation date itself | Selected price date = 2026-06-30 (Tuesday) for each priced holding | 0 holdings priced on another date | 0 of 70 on another date | ✅ PASS |
| FX-03 | ECB reference rates are those of the valuation date | Last ECB observation on or before the valuation date, per currency | all dated 2026-06-30 | 10/10 dated 2026-06-30; fixing time: 2.15 pm (C.E.T.) | ✅ PASS |

## Missing and stale prices

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| PRC-02 | Holdings without a primary price are identified and routed to alternative procedures | List holdings with no close on or before the valuation date; each must be a target for secondary evidence | every missing price has an alternative-evidence route | 1 missing: Beazley Plc | ✅ PASS |
| PRC-03 | No stale or zero-volume prices are used | Price date < valuation date (stale) or volume = 0 on the price date | 0 stale, 0 zero-volume | 0 stale, 0 zero-volume | ✅ PASS |

## Historical market prices

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| PRC-04 | Valuation-date closes are plausible versus the prior session | Day-on-day move of each selected close; flag \|move\| > 10% for review (data errors, unit changes) | no unexplained jumps | max \|move\| 6.79%; 0 flagged | ✅ PASS |
| PRC-05 | Unadjusted closes are used (not dividend-adjusted 'Adj Close') | Where Yahoo's Adj Close differs from Close on the valuation date, the price used must equal Close | 0 holdings valued at Adj Close | 34 holdings where Adj Close ≠ Close; 0 valued at Adj Close | ✅ PASS |

## FX conventions

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| FX-01 | ECB and fund rates use the same quotation (foreign currency per 1 EUR) | ECB series key EXR.D.<CCY>.EUR.SP00.A (denominator EUR); fund note 2 k) '1 EUR = x CCY'; compare levels | same convention; held-currency gaps ≤ 50 bp | 10 ECB series, denominator EUR: True; fund lines base EUR: 10; gaps (bp) CHF +3.5, DKK -0.7, GBP +5.0, SEK +25.6, USD -32.4 | ✅ PASS |
| FX-02 | Direction of the FX conversion is proven, not assumed | Revalue every non-EUR holding as q·p / rate (convention used) and as q·p × rate (inverted) | divide: all within 10 bp; inverted: all fail | divide: max error 0.0006 bp; inverted: min error 15.0% | ✅ PASS |
| FX-04 | Fund FX table is internally consistent (cross rates) | USD-based lines in note 2 k) recomputed from EUR-based lines | relative difference < 1e-6 | EUR/USD × USD/EUR: 1.0000000 vs 1.0000000; EUR→CAD via USD: 1.6216017 vs 1.6216017 | ✅ PASS |
| FX-05 | Size of the FX-source (timing) effect by currency | Exposure × (fund rate / ECB rate − 1): effect of a 14:15 CET ECB fixing vs the fund's closing rate | total below clearly trivial (EUR 83,644.46) | total -50,248.10; GBP -32,339.57, SEK -12,460.52, CHF -9,778.30, DKK 208.70, USD 4,121.58 | ✅ PASS |

## GBP vs GBp

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| UNIT-01 | London prices are quoted in pence and converted to pounds exactly once | Yahoo quote currency must be 'GBp' and the master multiplier 0.01 for every GBP holding; the raw close / fund-implied price must be ≈ 100 | GBp + 0.01 for all; raw ratio in [99, 101] | 15/15 GBp, multiplier 0.01: True; raw ratio range 100.0000–100.0000 (14 priced) | ✅ PASS |
| UNIT-02 | All other holdings are quoted in their trading currency, unscaled | Yahoo quote currency = holding currency and multiplier = 1 | 0 mismatches | 0 mismatches | ✅ PASS |

## Corporate actions and splits

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| CA-01 | Splits after the valuation date are reversed (Yahoo Close is split-adjusted) | Split events fetched from the valuation date to the run date; SQL reversal factor must equal the product of ratios | factor applied to every post-valuation split | 0 post-valuation split(s) found (history to run date) | ✅ PASS |
| CA-02 | Ex-dividend dates around the valuation date are handled | Dividends with ex-date in the price window; an ex-date ON the valuation date requires an ex-dividend price and a dividend receivable | ex-div price agreed; receivable recognised | 1 ex-date(s) in window 2026-06-22..2026-07-03; on valuation date: TTE.PA 0.85 on 2026-06-30: holding 90813 sh → accrual ≈ EUR 77,191.05; ex-div close price test AGREED; income receivable on portfolio EUR 271,332.74 — WARN = confirm the dividend is included in 'Income receivable on portfolio' (custodian income report) | ⚠️ WARN |
| CA-03 | Identifier changes before, and delistings after, the valuation date are reflected | Corporate-events register: instruments exchanged before the valuation date must be mapped to the new ISIN; delistings after it explain missing primary prices | new ISINs mapped; post-valuation delistings routed to alternative evidence | 1 identifier event(s) (new ISIN mapped: True); 2 post-valuation delisting/suspension event(s): Beazley Plc SUSPENSION 2026-10-01; Beazley Plc CANCELLATION 2026-10-02 | ✅ PASS |

## Materiality

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| MAT-01 | Materiality levels recomputed | OM = 0.50% × NAV; PM = 75% × OM; CTT = 5% × OM | SQL OM 1,672,889.17 / PM 1,254,666.88 / CTT 83,644.46 | OM 1,672,889.17 / PM 1,254,666.88 / CTT 83,644.46 | ✅ PASS |
| MAT-02 | Materiality conclusions re-derived | Classify NAV difference, price effect and unverified exposure against CTT / PM / OM | SQL: CLEARLY_TRIVIAL, CLEARLY_TRIVIAL, ABOVE_PERFORMANCE_MATERIALITY | re-performed: CLEARLY_TRIVIAL, CLEARLY_TRIVIAL, ABOVE_PERFORMANCE_MATERIALITY (unverified EUR 3,372,848.80) | ✅ PASS |

## Security identifier mapping

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| MAP-01 | ISINs are well-formed (independent ISO 6166 check-digit implementation) | Luhn check over the letter-expanded ISIN | 71/71 valid | 71/71 valid | ✅ PASS |
| MAP-02 | Mapping is one-to-one | No duplicate ISIN or ticker across the security master | 0 duplicates | {'isin': 0, 'yahoo_ticker': 0} | ✅ PASS |
| MAP-03 | ISIN country prefix agrees with the domicile used for the geographical classification | Compare ISIN prefix with domicile_iso2 (differences are possible, e.g. dual-listed issuers, and must be explained) | 0 unexplained differences | 0 differences | ✅ PASS |
| MAP-04 | Issuer names agree between the report and the price source | difflib similarity ≥ 0.8 or token containment (a different algorithm from the SQL Jaro-Winkler test) | every low match has a documented manual review | 0 low matches, 0 without manual review | ✅ PASS |
| MAP-05 | Listing venue in the master agrees with the price source | ISO 10383 MIC → expected Yahoo exchange code | 0 mismatches | 0 mismatches | ✅ PASS |
| MAP-06 | Price agreement corroborates each mapping | A wrong instrument (e.g. bearer vs participation share) would not price to the fund's value; largest \|difference\| across mapped holdings | ≤ 10 bp | 0.0006 bp over 70 holdings | ✅ PASS |

## Alternative price evidence

| ID | Objective | Procedure | Expected | Actual | Status |
|---|---|---|---|---|---|
| ALT-01 | Secondary vendor is reliable before it is relied upon | Compare the vendor's valuation-date close with the primary close for every other LSE holding it covers | ≥ 5 compared, all within 10 bp; SQL: RELIABLE | 13/13 agree (max \|diff\| 0.0003 bp); 1 not covered by vendor | ✅ PASS |
| ALT-02 | Beazley Plc: secondary close vs fund-implied price | Vendor valuation-date close (pence → pounds) / fund-implied price − 1; the fund-implied price is the item tested, never evidence | within 10 bp | close 12.87 vs implied 12.870000: +0.0002 bp | ✅ PASS |
| ALT-03 | Beazley Plc: possible misstatement bounded by prices traded on the valuation date | From the raw Form 8.3 / 8.5 / 8 (DD) dealing rows dated 30-Jun-2026: lowest and highest traded price, VWAP; value the holding at each bound | bounds ≤ clearly trivial (EUR 83,644.46); agree to SQL | 16 disclosures, 148 rows, range 12.8536–12.8725 GBP, VWAP 12.8625; misstatement EUR -4,297.88 to 655.25 | ✅ PASS |
| ALT-04 | Headline coverage counts only independent primary evidence | Coverage = MV of holdings with a primary-source close / total securities; secondary evidence reported separately; the fund's own price is never counted | SQL coverage 98.9541% = primary 98.9541% | re-performed primary coverage 98.9541%; secondary tier 1.0459% (not in headline) | ✅ PASS |

---
Statuses: PASS = re-performed result agrees; FAIL = disagreement requiring follow-up; WARN = holds with a caveat to read; INFO = evidence without pass/fail criterion; NOT_RUN = input not cached.
