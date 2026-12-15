# FundAudit — Valuation & NAV Testing Memo

**LUXFUNDS - EQUITY EUROPE** · valuation date **30 June 2026** · run `20261215T094631Z`

> Independent technical portfolio project. The procedures re-perform the portfolio valuation and NAV
> using public data; they are not an audit and do not constitute an audit opinion.

## 1. Objective and scope

Re-perform, independently of the fund's administrator, the valuation of the securities portfolio and the
net asset value of LUXFUNDS - EQUITY EUROPE as at 30 June 2026, as reported in the audited annual
report (statements on printed pages 20–25; accounting policies note 2 b) and 2 k)). Cash at banks and other
net assets are agreed to the report but not confirmed with third parties (outside scope).

## 2. Sources

| Source | Retrieved (UTC) | Records | Fingerprint |
|---|---|---|---|
| Annual report (audited) — LUXFUNDS 30.06.2026 | 2026-12-14T20:21:32+00:00 | 71 | 901159e5cf5207db… |
| Yahoo Finance (yfinance) closing prices | 2026-12-14T22:52:05+00:00 | 699 | 9b0e70ce0b29ff44… |
| ECB euro foreign exchange reference rates (EXR) | 2026-12-14T22:53:01+00:00 | 100 | 846b410b432b4efe… |
| LiveCharts end-of-day history (secondary vendor, reliability-tested) | 2026-12-14T23:33:42+00:00 | 140 | 72ac05c11f80391e… |
| Takeover Code Form 8 dealing disclosures (RNS via Investegate) | 2026-12-14T23:33:42+00:00 | 148 | 0a1daecf15e88357… |

## 3. Materiality

| Measure | Basis | EUR |
|---|---|---|
| Overall materiality | 0.50% of total net assets | 1,672,889.17 |
| Performance materiality | 75% of overall | 1,254,666.88 |
| Clearly trivial | 5% of overall | 83,644.46 |

## 4. Results at a glance

| Procedure | Result |
|---|---|
| Control totals (3-way) | 5/5 agreed to the cent |
| Casting & cross-casting | 36/36 pass |
| Independent price testing | 70 agreed (≤ 10 bp), 0 within tolerance, 0 exceptions, 1 not verified; largest difference 0.00 bp |
| Coverage by value | 98.95% of securities independently priced |
| FX rates vs ECB | AGREED: 5, WITHIN_TOLERANCE: 5 |
| Identifier mapping | VERIFIED: 69, VERIFIED_MANUAL: 1, NO_SOURCE_PRICE: 1 |
| Classification (p.25) | 22/22 buckets reconcile |
| NAV per share | 2/2 recalculate to the published 2-dp NAV |
| Independent NAV | EUR 334,529,264.96 vs reported EUR 334,577,833.77: difference EUR -48,568.81 (-0.0145%) → **CLEARLY_TRIVIAL** |
| NAV tolerance threshold | -0.0145% vs 0.50% (CSSF Circular 24/856 range for UCITS) → **WITHIN_THRESHOLD** |
| Price evidence tiers | primary 70, secondary 1, none 0 holdings; headline coverage counts primary only (98.95%) |
| Secondary vendor reliability | 13/13 London holdings agree with the primary source → **RELIABLE** |
| Independent NAV incl. secondary evidence | EUR 334,527,589.14; possible misstatement on the secondary-evidence holding EUR -4,297.88 … 655.25 |
| Independent re-performance (no DuckDB) | PASS 42, WARN 1 |

## 5. Control totals

| Control | Target (EUR) | Statement of net assets | Schedule of investments | Recomputed | Result |
|---|---|---|---|---|---|
| Securities portfolio at market value | 322,492,819.90 | 322,492,819.90 | 322,492,819.90 | 322,492,819.90 | PASS |
| Securities acquisition cost | 294,356,357.08 | n/a | 294,356,357.08 | 294,356,357.08 | PASS |
| Cash at banks | 19,919,446.53 | 19,919,446.53 | 19,919,446.53 | n/a | PASS |
| Other net assets/(liabilities) | -7,834,432.66 | n/a | -7,834,432.66 | -7,834,432.66 | PASS |
| Total net assets | 334,577,833.77 | 334,577,833.77 | 334,577,833.77 | 334,577,833.77 | PASS |

## 6. Independent valuation

| Currency | Holdings | Agreed | Not verified | Reported MV (EUR) | Price effect (EUR) | FX effect (EUR) | Coverage |
|---|---|---|---|---|---|---|---|
| EUR | 47 | 47 | 0 | 220,136,635.52 | 1.00 | 0.00 | 100.00% |
| GBP | 15 | 14 | 1 | 65,085,452.82 | 1.58 | -30,663.67 | 94.82% |
| CHF | 6 | 6 | 0 | 28,327,581.11 | 0.89 | -9,778.30 | 100.00% |
| SEK | 1 | 1 | 0 | 4,885,860.18 | -0.15 | -12,460.52 | 100.00% |
| DKK | 1 | 1 | 0 | 2,788,065.53 | 0.06 | 208.70 | 100.00% |
| USD | 1 | 1 | 0 | 1,269,224.74 | 0.01 | 4,121.58 | 100.00% |
| TOTAL | 71 | 70 | 1 | 322,492,819.90 | 3.39 | -48,572.20 | 98.95% |

The NAV difference of EUR -48,568.81 decomposes exactly into a **price effect of EUR 3.39**
and an **FX effect of EUR -48,572.20**. The FX effect arises because the fund converts at its own
closing rates (7-decimal rates in note 2 k, consistent with a 16:00 London closing fix) whereas this test uses the
ECB 14:15 CET reference rates; it is a timing/source difference, not a valuation error.

Largest absolute price differences:

| holding_id | description | yahoo_ticker | fund_implied_price_local | independent_price_local | price_diff_bp | price_status |
|---|---|---|---|---|---|---|
| H061 | HSBC Holdings Plc | HSBA.L | 14.308 | 14.308 | 0.0006 | AGREED |
| H006 | UBS Group Inc | UBSG.SW | 40.06 | 40.06 | 0.0006 | AGREED |
| H039 | Orange SA | ORA.PA | 16.505 | 16.505 | -0.0005 | AGREED |
| H011 | Anheuser-Busch InBev SA | ABI.BR | 72.66 | 72.66 | 0.0005 | AGREED |
| H019 | Beiersdorf AG | BEI.DE | 75.34 | 75.34 | -0.0005 | AGREED |

## 7. FX rates

| Currency | Fund rate (note 2 k) | ECB rate | ECB date | Diff (bp) | Exposure (EUR) | FX effect (EUR) | Result |
|---|---|---|---|---|---|---|---|
| GBP | 0.8613518 | 0.8618 | 2026-06-30 | +5.0 | 65,085,452.82 | -32,339.57 | AGREED |
| CHF | 0.9220816 | 0.9224 | 2026-06-30 | +3.5 | 28,327,581.11 | -9,778.30 | AGREED |
| SEK | 11.0652080 | 11.0935 | 2026-06-30 | +25.6 | 4,885,860.18 | -12,460.52 | WITHIN_TOLERANCE |
| DKK | 7.4749595 | 7.4744 | 2026-06-30 | -0.7 | 2,788,065.53 | 208.70 | AGREED |
| USD | 1.1431000 | 1.1394 | 2026-06-30 | -32.4 | 1,269,224.74 | 4,121.58 | WITHIN_TOLERANCE |

## 8. NAV and NAV per share

| Class | Shares | Net assets (EUR) | Published NAVps | Recalculated | Independent NAVps | Diff | 1-year return | Result |
|---|---|---|---|---|---|---|---|---|
| A | 1,200,744.7439 | 260,520,041.90 | 216.97 | 216.9654 | 216.9339 | -0.0166% | 16.03% | PASS / WITHIN_THRESHOLD |
| M | 479,889.0670 | 74,057,791.87 | 154.32 | 154.3227 | 154.3003 | -0.0127% | 16.41% | PASS / WITHIN_THRESHOLD |

Independent NAV includes EUR 3,372,848.80 of securities at reported value because no independent
price was available (1 holding) → ABOVE_PERFORMANCE_MATERIALITY.

## 9. NAV evidence bridge

Step 4 is the baseline independent NAV (primary evidence only). Steps 5–7 show what the secondary evidence adds; they do not
replace step 4. Step 9 bounds the possible error on holdings valued with secondary evidence.

| Step | Line item | Amount (EUR) | NAV (EUR) | Range (EUR) | Assessment | Evidence |
|---|---|---|---|---|---|---|
| 1 | Reported NAV (audited annual report, statement of net assets) | n/a | 334,577,833.77 |  |  | PDF p.20 |
| 2 | Price effect: 70 holdings re-priced at primary-source closes (fund FX rates) | 3.39 | n/a |  |  | Yahoo Finance unadjusted Close, 30-Jun-2026 |
| 3 | FX effect: ECB reference rates instead of fund closing rates (primary-priced holdings) | -48,572.20 | n/a |  |  | ECB EXR 30-Jun-2026 vs note 2 k) |
| 4 | Independent NAV: primary evidence (holdings without primary close at reported value) | n/a | 334,529,264.96 |  | CLEARLY_TRIVIAL | v_nav_independent (baseline) |
| 5 | Price effect: 1 holding(s) at secondary-source close (fund FX rates) | 0.08 | n/a |  |  | Secondary vendor, reliability-tested; Form 8 dealing range |
| 6 | FX effect on secondary-evidence holding(s): ECB vs fund rate | -1,675.90 | n/a |  |  | ECB EXR |
| 7 | Independent NAV: including secondary evidence | n/a | 334,527,589.14 |  | CLEARLY_TRIVIAL | Supplementary; does not replace step 4 |
| 8 | Residual securities with no independent price evidence | 0.00 | n/a |  | BELOW_PERFORMANCE_MATERIALITY |  |
| 9 | Possible misstatement on secondary-evidence holding(s): fund price vs lowest / highest price traded on the valuation date | n/a | n/a | -4,297.88 … 655.25 | CLEARLY_TRIVIAL | Takeover Code Form 8 disclosures (RNS), dealing date 30-Jun-2026 |

## 10. Price evidence where the primary source has no history

### Beazley Plc (GB00BYQ0JC66, BEZ.L)

| Metric | Value |
|---|---|
| Fund-implied price (item tested — not evidence) | 12.8700 GBP |
| Secondary vendor close (LiveCharts, 30 Jun 2026) | 12.8700 GBP (1287.00 GBp), volume 1,070,010 |
| Secondary vs fund-implied | 0.0002 bp |
| Secondary vendor reliability (other LSE holdings vs primary) | RELIABLE: 13/13 agree, max 0.0003 bp |
| Takeover Code dealing disclosures, dealing date = valuation date | 16 disclosures by 15 disclosers, 148 dealing lines (FORM_8_3, FORM_8_DD, FORM_8_5) |
| Range of prices dealt on the valuation date | 12.8536 – 12.8725 GBP |
| Volume-weighted price of disclosed dealings | 12.8625 GBP |
| Fund-implied price inside the dealing range | Yes |
| Possible misstatement at range low / high | EUR -4,297.88 / EUR 655.25 (clearly trivial threshold EUR 83,644.46) |
| Offer consideration (corroborative only) | 13.1000 GBP → CORROBORATED |
| Conclusion | **AGREED_SECONDARY_SOURCE** |

Corporate-action timeline (primary RNS sources in `data/reference/corporate_events.csv`):

| Date | Event | Detail |
|---|---|---|
| 02 Mar 2026 | offer announced | Rule 2.7 announcement: recommended cash offer by Zurich Insurance Group; 1,310p cash + 25p Permitted Dividend (total value 1,335p); offer period began after 16-Jan-2026 |
| 26 Mar 2026 | scheme document | Scheme Document published |
| 22 Apr 2026 | shareholder approval | Results of Court Meeting and General Meeting |
| 14 Sep 2026 | conditions satisfied | Satisfaction of certain (regulatory) conditions announced |
| 22 Sep 2026 | court sanction | Court Order sanctioning the scheme of arrangement |
| 30 Sep 2026 | last day of dealings | Last day of dealings; Scheme Record Time 6.00 p.m. |
| 01 Oct 2026 | suspension | Scheme effective; dealings suspended by 7.30 a.m.; holders entitled to 1,310 pence per Scheme Share |
| 02 Oct 2026 | cancellation | Admission to trading on the London Stock Exchange cancelled with effect from 08:00 (LSE notice; SEDOL BYQ0JC6, LEI 213800VTOMUWD41GIT12) |
| 15 Oct 2026 | settlement | Latest date for despatch of cheques / CREST settlement of the consideration |

The holding was still listed and trading on 30 June 2026; the primary source has no history because the line was
cancelled from the Official List after the takeover completed. The fund's own price is the item under test and is never used as
evidence. Headline coverage counts primary evidence only; the secondary result is reported separately and the exception stays open
until the LSE official close is obtained from a licensed terminal (`docs/beazley_price_investigation.md`).

## 11. Identifier mapping — items requiring judgement

The annual report lists holdings by description only (no ISINs). Every holding was mapped to an ISIN and
Yahoo Finance ticker in `data/reference/security_master.csv` and the mapping was evidenced by ISIN check digit,
quote currency, issuer-name similarity and price agreement on the valuation date. Items needing judgement:

| holding_id | description | isin | yahoo_ticker | verification_status | manual_review_note |
|---|---|---|---|---|---|
| H005 | Roche Holding Ltd Partizsch | CH1499059983 | ROP.SW | VERIFIED_MANUAL | Instrument change: the non-voting Genussschein line ROG (ISIN CH0012032048) last traded on SIX on 16-Mar-2026 and was exchanged 1:1 into participation certificates trading as ROP (ISIN CH1499059983) from 17-Mar-2026 (Roche investor update 16-Mar-2026). 'Partizsch' in the report = Partizipationsschein. Yahoo ROG.SW returns HTTP 404; RO.SW is the voting bearer share (different instrument, ~1.9% price gap) and was rejected. |
| H057 | Beazley Plc | GB00BYQ0JC66 | BEZ.L | NO_SOURCE_PRICE | ISIN GB00BYQ0JC66 / SEDOL BYQ0JC6 / LEI 213800VTOMUWD41GIT12 confirmed by the LSE cancellation notice (RNS 02-Oct-2026). Acquired by Zurich Insurance Group via scheme of arrangement (Rule 2.7 announcement 02-Mar-2026; effective 01-Oct-2026; 1,310p cash); dealings suspended 01-Oct-2026, admission to trading cancelled 08:00 02-Oct-2026. Yahoo holds no BEZ.L history for June 2026, so the valuation-date price is tested with secondary evidence (data/reference/alt_evidence_targets.csv). |

## 12. Independent re-performance

A second, independent implementation in pure Python (`fundaudit.validation`, no DuckDB, `Decimal`
arithmetic, a second PDF extraction from word geometry) re-performs the method and compares its answers with the SQL warehouse.
43 checks: PASS 42, WARN 1. Full list: `output/independent_validation.md`.

| Area | PASS | WARN |
|---|---|---|
| Portfolio completeness | 6 | 0 |
| Portfolio valuation | 3 | 0 |
| Price/FX decomposition | 2 | 0 |
| NAV reconciliation | 5 | 0 |
| Valuation date alignment | 2 | 0 |
| Missing and stale prices | 2 | 0 |
| Historical market prices | 2 | 0 |
| FX conventions | 4 | 0 |
| GBP vs GBp | 2 | 0 |
| Corporate actions and splits | 2 | 1 |
| Materiality | 2 | 0 |
| Security identifier mapping | 6 | 0 |
| Alternative price evidence | 4 | 0 |

Checks not marked PASS:

- **CA-02 WARN** — Ex-dividend dates around the valuation date are handled: 1 ex-date(s) in window 2026-06-22..2026-07-03; on valuation date: TTE.PA 0.85 on 2026-06-30: holding 90813 sh → accrual ≈ EUR 77,191.05; ex-div close price test AGREED; income receivable on portfolio EUR 271,332.74 WARN = confirm the dividend is included in 'Income receivable on portfolio' (custodian income report)

## 13. Exceptions and open items

| exception_no | severity | area | ref | item | status | amount (EUR) |
|---|---|---|---|---|---|---|
| 1 | LOW | Valuation | H057 | Beazley Plc (BEZ.L): no primary-source close; exposure EUR 3,372,848.80; bounded error EUR 4,297.88 | NOT_VERIFIED (primary source) / secondary evidence: AGREED_SECONDARY_SOURCE / offer-price test: CORROBORATED | 4,297.88 |

- **Beazley Plc** (GB00BYQ0JC66, EUR 3,372,848.80, 1.01% of NAV): the primary source holds no close for 30 June 2026. Secondary evidence: LiveCharts close 12.8700 GBP (0.00 bp from the fund-implied price 12.8700); vendor reliability RELIABLE (13/13); 16 Takeover Code dealing disclosures for the valuation date bound the possible misstatement to EUR -4,297.88 … 655.25 → **AGREED_SECONDARY_SOURCE**. Follow-up (open): confirm the LSE official closing price on Bloomberg or LSEG (`docs/beazley_price_investigation.md`) and file the export with the workpaper.

## 14. Observations

- **% of NAV column:** 5 of 71 printed percentages differ from MV / NAV by more than half a printed unit
  (max 0.0056 percentage points, all within one unit). The report footnote acknowledges rounding differences; no impact on NAV.
- **Stale prices:** 0 holding(s) priced with a close older than the valuation date.
- **Price units:** London-listed securities are quoted by Yahoo in pence (GBp); a 0.01 multiplier is applied per the security master.
- **Corporate actions:** Yahoo closes are split-adjusted retroactively; splits after the valuation date are detected and reversed.
  Identifier changes and takeovers are recorded in the corporate-events register (`data/reference/corporate_events.csv`).

## 15. Conclusion

All control totals agree to the cent and the statements cast and cross-cast.
Independent revaluation of 70 of 71 holdings (98.95% of market value)
results in a price effect of EUR 3.39, which is clearly trivial.
The total NAV difference of EUR -48,568.81 (-0.0145%) is clearly trivial
and within the NAV error tolerance threshold. 1 holding(s) remain open: no primary-source close exists for the valuation date. Secondary evidence result: agreed secondary source; the exception is kept open and is not counted in headline coverage.
