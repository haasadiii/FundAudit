# Methodology

## 1. Scope

| Item | In scope | Evidence |
|---|---|---|
| Securities portfolio (71 listed equities) | Existence of a quoted price, valuation, FX conversion | Yahoo Finance close, ECB reference rate |
| Acquisition cost | Agreement and footing only | Annual report |
| Cash at banks, other net assets/(liabilities) | Agreement and recomputation from the statement of net assets | Annual report (no third-party confirmation) |
| NAV and NAV per share | Recalculation, independent NAV, materiality | Derived |
| Classification disclosures (p.25) | Recalculation | Holding attributes in security master |

Valuation policy tested: note 2 b), "*last available closing price applicable on the valuation day*", and
note 2 k), conversion at "*the exchange rate prevailing on the date of the financial statements*".

## 2. Materiality

| Measure | Basis | Rationale |
|---|---|---|
| Overall (OM) | 0.5 % × total net assets | NAV is the key metric for fund investors (subscriptions and redemptions dealt at NAV) |
| Performance (PM) | 75 % × OM | Low expected misstatement in a listed-equity fund with clean prior data |
| Clearly trivial (CTT) | 5 % × OM | Threshold for accumulating differences |
| NAV-error threshold | 0.5 % of NAV | CSSF Circular 24/856 range for UCITS (0.5 %–1 %); conservative default |

## 3. Procedures

### P3: Control totals (three-way)
Each target in `config/fundaudit.toml [control_totals]` is compared with:
(a) the statement of net assets (p.20), (b) the schedule of investments totals (p.24), and
(c) an independent recomputation: Σ holdings, or receivables less liabilities for *other net assets*,
or holdings + cash + other for total net assets. PASS requires all available legs to agree to ≤ EUR 0.005.

### P4: Casting and cross-casting (36 checks)
- Statement of net assets: assets, liabilities, net assets, share-class breakdown.
- Statement of operations: income, expenses, NII, realised result, result of operations, capital movements,
  NAV roll-forward (opening + changes = closing).
- Cross-casting: closing NAV across p.20, p.21 and p.22; prior-year TNA vs opening NAV; shares roll-forward
  (opening + issued + redeemed = closing) and agreement to shares outstanding; NAV per share p.20 vs p.22.
- Schedule: currency sub-totals (cost and MV), investments + cash + other = total, percentages foot to 100 %,
  Σ holding % = investments %, per-holding % of NAV within one printed unit.
- Classification buckets foot to their printed totals, and the totals equal the investments % of NAV.

### P5: Identifier mapping
The schedule lists no identifiers, so each `(currency, description)` maps to an ISIN and a Yahoo ticker in
`data/reference/security_master.csv`. Evidence per holding:

| Test | Pass condition |
|---|---|
| Uniqueness | exactly one master row |
| ISIN | ISO 6166 check digit valid |
| Quote currency | Yahoo `currency` equals the expected quote currency, and its uppercase equals the holding currency (`GBp` → `GBP`) |
| Name | Jaro-Winkler ≥ 0.80 on normalised names (accents, punctuation, legal forms removed) |
| Price | valuation-date close agrees with the fund-implied price |

Outcome: `VERIFIED`, `VERIFIED_MANUAL` (analyst note with evidence), `NO_SOURCE_PRICE`, or a failure status.

### P6–P8: Price testing and revaluation
- Price = Yahoo `Close` with `auto_adjust=False`, the **last on or before** the valuation date. A price older
  than the valuation date is flagged as stale.
- Yahoo back-adjusts `Close` for splits. The split factor for events **after** the valuation date is applied
  to recover the as-at price.
- `price_multiplier` converts the quote unit (LSE pence → GBP).
- Valuation difference decomposition (exact identity, tested):

```
price effect = q·(p − p_fund)/f      FX effect = q·p·(1/e − 1/f)
```

### P9: NAV
`independent NAV = Σ independent MV (verified) + Σ reported MV (not verified) + cash + other net assets`.
The difference is assessed against CTT / PM / OM and against the NAV-error threshold. It is allocated to share
classes pro rata to class net assets, which holds for a pooled portfolio. Published NAV per share is
recalculated as `round(class net assets / shares, 2)`.

### P11: Alternative procedures (offer consideration)
Where no independent close exists, the fund-implied price is compared with documented corroborative evidence
in `data/reference/manual_price_evidence.csv`. For a pending cash offer the expected relationship is a small
discount to the consideration (0 – 5 %). The result is reported as *corroborated*, not *verified*. It tests
reasonableness only and is never used as the valuation-date price.

### P12: Exceptions
`v_exceptions` unions every non-passing item. Severity:
- **HIGH**: structural failure (control total, unmapped, unparsed line, NAV-threshold breach), or an amount
  above PM that is not corroborated.
- **MEDIUM**: above CTT, or unverified but corroborated.
- **LOW**: clearly trivial or informational. This includes a holding without a primary close whose secondary
  evidence agrees and whose bounded misstatement is at or below CTT. Such an item stays **OPEN** until a
  licensed-terminal close is filed.

### Price evidence hierarchy (v2)

| Tier | Evidence | Counts toward headline coverage |
|---|---|---|
| PRIMARY | Yahoo Finance unadjusted close for the valuation date | Yes |
| SECONDARY | A second end-of-day vendor that agrees with the primary source on every other holding it covers (P13), **and** prices actually dealt on the valuation date (P14) | No: reported separately |
| NONE | No independent evidence | No |

The fund-implied price is the item under test. It is never evidence of itself, so it can never move a
holding into a higher tier. Headline coverage is deliberately **not** forced to 100 %.

### P13: Secondary vendor reliability
Before a second vendor is relied on for a holding the primary source cannot price, its valuation-date close is
compared with the primary close for every other holding on the same exchange (`role = RELIABILITY_SAMPLE` in
`data/reference/alt_evidence_targets.csv`). The comparison uses the same unit conventions: the vendor quotes
LSE shares in pence, and the primary close is the split-reversed as-traded close × the unit multiplier.

The vendor is **RELIABLE** only if:
- at least `secondary_reliability_min_sample` holdings (5) were compared, and
- every comparison is AGREED (≤ 10 bp).

Otherwise it is NOT_DEMONSTRATED, and nothing from that vendor is used. A sample disagreement is also logged
as a *Price evidence* exception.

A vendor row that repeats the previous day's open, high, low, close and volume exactly is flagged as
**carried forward**. It is not an observation of trading on that date.

### P14: Prices dealt on the valuation date (Takeover Code)
During an offer period, Rule 8 of the UK Takeover Code requires every 1 % holder (Form 8.3), exempt principal
trader (Form 8.5) and the offeror (Form 8 (DD)) to publish each dealing by 3.30 p.m. on the next business day.

The pipeline:
- downloads every disclosure published in the window and stores the raw page with its SHA-256;
- parses discloser, dealing date, side, quantity and price;
- normalises pence and pounds, using the unit on the price itself, else the column header, else UNKNOWN (never guessed);
- keeps only share dealings whose dealing date is the valuation date.

The range of prices dealt bounds the possible misstatement:

```
misstatement at range low  = q × (P_low  − p_fund) / f
misstatement at range high = q × (P_high − p_fund) / f
```

Conclusion for the holding:
- `AGREED_SECONDARY_SOURCE`: reliable vendor, close not carried forward, close within 10 bp of the fund
  price, and the fund price lies inside the dealing range (± 0.10 %).
- `WITHIN_TOLERANCE_SECONDARY_SOURCE`: within the price tolerance, but a range condition fails.
- `EXCEPTION_SECONDARY_SOURCE`: outside tolerance.
- `SECONDARY_SOURCE_NOT_RELIABILITY_TESTED`, `SECONDARY_PRICE_CARRIED_FORWARD`, `DEALING_RANGE_ONLY` and
  `NO_SECONDARY_EVIDENCE`: the evidence is not used.

### P15: NAV evidence bridge
`v_nav_evidence_bridge` keeps the baseline (step 4, primary evidence only) unchanged:

| Step | Content |
|---|---|
| 1 | Reported NAV |
| 2–3 | Price effect and FX effect at primary closes |
| 4 | Baseline independent NAV |
| 5–6 | Price and FX effect of the secondary-evidence holdings |
| 7 | Independent NAV including secondary evidence (supplementary) |
| 8 | Residual securities with no independent evidence |
| 9 | Range of possible misstatement from P14 |

### P16: Independent re-performance (`fundaudit validate`)
`fundaudit.validation` is a second implementation of the method in pure Python. It has no DuckDB and no SQL,
uses `Decimal` arithmetic and does its own price and ECB selection. It re-performs each procedure and
compares its answers with the SQL warehouse. It runs from the deliverables alone
(`output/*.csv`, `run_manifest.json`, `data/processed`, `data/raw`), so a reviewer without DuckDB can re-perform the work.

| Area | Checks | What is re-performed independently |
|---|---|---|
| Portfolio completeness | COMP-01…06 | holdings ↔ master ↔ valuation one-to-one; Decimal footing to printed totals and control totals; currency sub-totals; zero unparsed lines; statement of net assets; **a second PDF extraction from word coordinates** (pdfplumber `extract_words`) |
| Portfolio valuation | VAL-01…03 | fund-implied prices, independent market values and price-test statuses per holding |
| Price / FX decomposition | VAL-04, VAL-05 | identity price + FX = total per holding; path-dependence (interaction) term |
| NAV reconciliation | NAV-01…05 | NAV re-cast; independent NAV; CSSF threshold; NAV per share; bridge step 7 |
| Valuation date alignment | PRC-01, FX-03 | every primary close and ECB rate is dated 30-Jun-2026 (or explained) |
| Missing and stale prices | PRC-02, PRC-03 | missing prices routed to alternative evidence; no stale or zero-volume closes |
| Historical market prices | PRC-04, PRC-05 | day-on-day plausibility; unadjusted Close used, never dividend-adjusted Adj Close |
| FX conventions | FX-01, FX-02, FX-04, FX-05 | same quotation (CCY per EUR); direction proven by the inverse error; cross-rate consistency; FX effect by currency |
| GBP vs GBp | UNIT-01, UNIT-02 | London quotes are in pence and converted to pounds exactly once (× 0.01); every other holding is quoted unscaled in its trading currency |
| Corporate actions and splits | CA-01…03 | post-valuation split reversal; ex-dividend dates around the valuation date; identifier changes and delistings |
| Materiality | MAT-01, MAT-02 | OM / PM / CTT recomputed; conclusions re-derived |
| Security identifier mapping | MAP-01…06 | ISIN check digits (own Luhn implementation), one-to-one mapping, ISIN country vs domicile, issuer-name match, listing venue vs price source, price agreement corroborating each mapping |
| Alternative price evidence | ALT-01…04 | vendor reliability, secondary close vs fund price, dealing-range bound, evidence tier and coverage |

Status: PASS, WARN (holds with a caveat that a reviewer must read) or FAIL. A FAIL makes `fundaudit validate`
exit with status 1. The suite includes a negative test: a wrong SQL market value must make VAL-02 and
NAV-02 fail.

## 4. Reproducibility controls

| Control | Mechanism |
|---|---|
| Same document | SHA-256 pinned in config; mismatch aborts |
| Same secondary evidence | Every vendor and RNS page cached with SHA-256 in `data/raw/evidence/alt_evidence.manifest.json` |
| Same market data | Raw responses cached with URL, UTC timestamp and SHA-256; `--offline` re-performs from cache |
| Same code / environment | `run_manifest.json` records package versions, config hash and source hashes |
| Clean state | Warehouse rebuilt from scratch on every run |
| Second implementation | `fundaudit validate` re-performs the method without DuckDB and must agree with the SQL results |
