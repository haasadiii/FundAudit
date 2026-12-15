# FundAudit: independent fund valuation and NAV re-performance

[![CI](https://github.com/haasadiii/FundAudit/actions/workflows/ci.yml/badge.svg)](https://github.com/haasadiii/FundAudit/actions/workflows/ci.yml)
[![Results page](https://img.shields.io/badge/results-online-1d6b58)](https://haasadiii.github.io/FundAudit/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

FundAudit recomputes the **portfolio valuation and net asset value** of **LUXFUNDS – Equity Europe**, a
Luxembourg UCITS equity fund, at **30 June 2026**. It starts from the fund's audited annual report and uses
only public market data. It works the way an auditor would: agree control totals, price every holding
independently, test FX rates, rebuild the NAV, and check the whole method a second time with separate code.

**[▶ View the results online](https://haasadiii.github.io/FundAudit/)**. The page is built from the files in `output/`.

**At a glance**

- **Independent NAV EUR 334,529,264.96** against a reported EUR 334,577,833.77: a difference of
  **−0.0145 %**, clearly trivial. Prices explain only EUR +3.39 of it; the rest comes from the time of day
  at which FX rates are fixed.
- **70 of 71 holdings priced independently**, all agreeing within 0.0006 bp. The one exception, Beazley, was
  delisted after the valuation date. Secondary evidence bounds its possible error to EUR −4,297.88 … +655.25,
  and it stays an open item rather than being forced to agree.
- **5/5 control totals** agree to the cent, **36/36** casting checks pass and **71/71** holdings are extracted
  from the PDF with no unparsed lines.
- **A second implementation** in pure Python, without the SQL engine, re-performs 43 checks: 42 pass and
  1 warning.

**Version 2.1.0** · [Changelog](CHANGELOG.md) · [Release notes](docs/release_notes_v2.0.0.md) · [Methodology](docs/methodology.md) · [Beazley investigation](docs/beazley_price_investigation.md)

Python · pandas · SQL / DuckDB · pdfplumber · yfinance · ECB Data API · pytest · Streamlit · GitHub Actions

> Independent technical portfolio project. It re-performs audit-style procedures on public data and is
> **not** an audit, does not express an audit opinion, and is not affiliated with LUXFUNDS, Spuerkeess
> Asset Management or the fund's auditor.

---

## Results (offline re-run of 15 Dec 2026 from the sources cached on 14 Dec)

| Procedure | Result |
|---|---|
| Control totals: securities MV, acquisition cost, cash, other net assets, total net assets | **5/5 agreed to the cent**, each three ways (statement of net assets, schedule of investments, independent recomputation) |
| Casting & cross-casting of statements (p.20–25) | **36/36 pass** |
| Holdings extracted from the PDF | **71/71**, zero unparsed lines. A second, independent extraction from word coordinates agrees. |
| Independent price testing (primary source) | **70 agreed** (largest difference 0.0006 bp) · **1 not verified** (Beazley, see below) |
| Coverage by value, primary evidence only | **98.95 %**. Deliberately not forced to 100 %. |
| Beazley: secondary evidence | Vendor close **agrees** (0.0002 bp); vendor reliable on **13/13** other LSE holdings; prices dealt on 30 June bound the error to **EUR −4,297.88 … +655.25** |
| FX rates (fund note 2 k vs ECB) | 5 agreed (≤ 10 bp) · 5 within tolerance (≤ 50 bp, fixing-time difference) · 0 exceptions |
| Identifier mapping | 69 verified automatically · 1 verified manually (Roche) · 1 without a primary source price (Beazley) |
| Industrial & geographical classification | **22/22** buckets reconcile to p.25 |
| NAV per share (classes A, M) | **2/2** recalculate to the published 216.97 / 154.32 |
| **Independent NAV** | **EUR 334,529,264.96** vs reported EUR 334,577,833.77 → difference **EUR −48,568.81 (−0.0145 %)**: clearly trivial, within the NAV-error threshold |
| …of which price effect | **EUR +3.39** |
| …of which FX source effect (ECB 14:15 CET vs fund closing rates) | EUR −48,572.20 |
| Independent NAV including secondary evidence (supplementary) | EUR 334,527,589.14 |
| Independent re-performance (pure Python, no DuckDB) | **43 checks: 42 PASS, 1 WARN, 0 FAIL** |
| Exceptions log | 1 open item (**LOW**): Beazley, pending a licensed-terminal close |

Materiality: overall 0.5 % of NAV (EUR 1,672,889), performance materiality 75 % (EUR 1,254,667),
clearly trivial 5 % (EUR 83,644). All three thresholds are configurable.

| Dashboard: overview | Dashboard: Beazley price evidence |
|---|---|
| ![Dashboard overview: KPI tiles and results at a glance](docs/images/dashboard_overview.png) | ![Beazley price evidence: vendor close, reliability and prices dealt on 30 June 2026](docs/images/dashboard_price_evidence.png) |

### Findings that needed judgement

1. **Roche: instrument change.** The report lists *"Roche Holding Ltd Partizsch"*. Yahoo's historic
   Genussschein ticker `ROG.SW` returns HTTP 404. The ROG line last traded on SIX on 16 March 2026 and was
   exchanged 1:1 into **participation certificates (`ROP`, ISIN CH1499059983)**. "Partizsch" is
   *Partizipationsschein*. `RO.SW` (the voting bearer share) is the obvious-looking substitute but a different
   instrument, about 1.9 % apart, so it was rejected. ROP.SW closes at 332.80 CHF, matching the
   fund-implied price exactly.
2. **Beazley: delisted after the valuation date.**
   - **Situation.** Zurich acquired Beazley by scheme of arrangement:
     - Rule 2.7 announcement on 2 March 2026;
     - last day of dealings on 30 September;
     - LSE cancellation on 2 October 2026.

     On 30 June the shares still traded normally, but Yahoo no longer holds their history. There is no
     primary-source close for EUR 3.37 m (1.01 % of NAV, above performance materiality).
   - **v2 evidence.** Two independent kinds:
     - **a secondary end-of-day vendor.** LiveCharts gives 1,287.00p, equal to the fund-implied price.
       It was first proven reliable against the primary source on the 13 other LSE holdings it covers.
     - **prices actually dealt on 30 June.** 16 Takeover Code dealing disclosures by 15 parties, including
       Zurich, range from 1,285.36p to 1,287.25p. They bound the possible misstatement to EUR −4,297.88 …
       +655.25, which is clearly trivial.
   - **Conclusion.** The fund's own price is never evidence. Headline coverage stays at 98.95 %. The exception
     is kept **open at LOW** until the LSE official close is filed from Bloomberg or LSEG; the exact
     retrieval steps are in [`docs/beazley_price_investigation.md`](docs/beazley_price_investigation.md).
3. **FX fixing time.** The fund converts at 7-decimal closing rates (consistent with a 16:00 London fix).
   The ECB publishes 14:15 CET reference rates. The gaps on the held currencies (−32 bp USD to +26 bp SEK)
   explain the whole NAV difference. The valuation difference is decomposed exactly into price and FX
   effects, so a source/timing difference is never confused with a pricing error.
4. **TotalEnergies ex-dividend on the valuation date.** EUR 0.85 per share went ex on 30 June. The ex-dividend
   close was used and agrees. The implied receivable of about EUR 77,191 should sit within *income receivable
   on portfolio* (EUR 271,332.74); this is to confirm with the custodian's income report (re-performance
   check CA-02, WARN).
5. **"% of NAV" column.** 5 of 71 printed percentages differ from MV / NAV by slightly more than half a
   printed unit (max 0.0056 pp). This is consistent with the report's footnote on rounding and has no NAV
   impact.
6. **The controls caught my own error.** During development the completeness control flagged a holding
   (UBS Group) missing from the security master. It was reported as *unmapped* rather than silently dropped.

---

## How it works

```mermaid
flowchart LR
    A[Annual report PDF<br/>luxfunds.lu<br/>SHA-256 pinned] --> B[pdfplumber extraction<br/>p.20-25, notes 2 b / 2 k<br/>page+line lineage]
    M[Security master<br/>ISIN / ticker / GBp / sector] --> D
    Y[Yahoo Finance<br/>unadjusted Close · splits] --> D
    E[ECB Data API<br/>EXR reference rates] --> D
    L[Secondary vendor<br/>EOD history] --> D
    R8[RNS Form 8 dealing<br/>disclosures] --> D
    C[Corporate-events<br/>register] --> D
    B --> D[(DuckDB warehouse<br/>exact DECIMAL amounts)]
    D --> S[SQL audit procedures<br/>controls · casting · pricing · FX · NAV<br/>mapping · evidence tiers · NAV bridge]
    S --> X[v_exceptions]
    S --> W[Excel workpaper<br/>21 sheets]
    S --> MM[Memo .md]
    S --> U[Streamlit dashboard]
    S -. deliverables .-> V[Independent re-performance<br/>pure Python + Decimal<br/>no DuckDB]
    B -. second extraction .-> V
```

| Stage | Module | What it does |
|---|---|---|
| Acquire | `sources.py` | Downloads the report, checks `%PDF`, and verifies **SHA-256** against the pinned value in config. Stops if the document changed. |
| Extract | `extract/statements.py` | Finds pages by header (sub-fund + statement title), not by fixed index. Uses anchored regexes per line type and parses amounts to `Decimal`. Records `page`, `line_no` and `raw_line` for every figure. Any line that matches no rule is kept as *unparsed*, so completeness is testable. |
| Map | `reference/security_master.py` | Analyst mapping description → ISIN → Yahoo ticker, with ISIN check digit, quote units (GBp × 0.01), domicile and sector. Manual-review rows must carry an evidence note. |
| Price | `market/yahoo.py` | `auto_adjust=False` *Close* (never dividend-adjusted). History runs to the run date so later **splits are reversed**. |
| FX | `market/ecb.py` | ECB SDMX `EXR.D.<CCY>.EUR.SP00.A` in CSV, with raw response, URL, timestamp and hash cached. |
| Secondary evidence | `market/alt_evidence.py`, `market/form8.py` | For holdings without a primary close: a second vendor's end-of-day history, and Takeover Code Form 8.3 / 8.5 / 8 (DD) disclosures parsed into dealings (pence / pounds normalised, never guessed). Every page is cached with its SHA-256. |
| Test | `sql/*.sql` | All audit procedures are **DuckDB SQL views**, with thresholds read from `ref_parameters`. |
| Re-perform | `validation/reperform.py` | A second implementation of the method in pure Python and `Decimal`, compared check by check with the SQL results (`fundaudit validate`). |
| Report | `reporting/` | 21-sheet Excel workpaper, Markdown memo, CSV deliverables and a run manifest (package versions, source hashes, headline results). |

### Valuation maths

For every holding with quantity *q*, reported market value *MV*, fund FX rate *f* (note 2 k, CCY per EUR), ECB rate *e* and independent close *p*:

```
fund-implied price      p_fund = MV × f / q
independent MV (EUR)    MV_ind = q × p / e
price effect            q × (p − p_fund) / f
FX effect               q × p × (1/e − 1/f)
price effect + FX effect = MV_ind − MV      (exact identity, tested)
```

Price status: **AGREED** ≤ 10 bp < **WITHIN_TOLERANCE** ≤ 50 bp < **EXCEPTION**. No independent price → **NOT_VERIFIED** (never dropped).

### Price evidence hierarchy

| Tier | Evidence | In headline coverage |
|---|---|---|
| PRIMARY | Yahoo Finance unadjusted close on the valuation date | Yes |
| SECONDARY | A vendor proven reliable against the primary source on the other holdings, **and** the range of prices dealt on the valuation date | No: reported separately |
| NONE | Nothing independent | No |

The fund-implied price is the item under test and can never promote a holding to a higher tier. A vendor
that fails the reliability test, a carried-forward vendor price, or a price that disagrees with the fund are
all rejected as evidence. Each of these has a negative test.

### Audit procedures

| Ref | Procedure | Assertion | Implementation |
|---|---|---|---|
| P1 | Source integrity (pinned SHA-256) | Evidence | `sources.py` |
| P2 | Extraction completeness (0 unparsed lines) | Completeness | `pdf_unparsed_lines` |
| P3 | Control totals, three-way | Accuracy | `v_control_reconciliation` |
| P4 | Casting & cross-casting (net assets, operations, statistics, schedule, shares roll-forward, % of NAV) | Accuracy / presentation | `v_casting_checks`, `v_pct_nav_recalc` |
| P5 | Identifier mapping evidence (ISIN check digit, quote currency, name match, price) | Reference data | `v_mapping_verification` |
| P6 | Independent price testing, last close on/before valuation date | Valuation | `v_independent_valuation` |
| P7 | FX rates vs ECB, exposure-weighted effect | Valuation | `v_fx_comparison` |
| P8 | Independent revaluation, price vs FX decomposition | Valuation | `v_valuation_summary` |
| P9 | Independent NAV vs materiality and CSSF 24/856 threshold; NAV per share | Valuation / accuracy | `v_nav_independent`, `v_nav_per_share` |
| P10 | Classification recalculation (p.25) | Disclosure | `v_classification_recon` |
| P11 | Offer-consideration reasonableness test (corroborative only) | Valuation | `ref_manual_evidence` |
| P12 | Exceptions log with severity driven by materiality | Reporting | `v_exceptions` |
| P13 | Secondary vendor reliability vs primary source | Reliability of evidence | `v_secondary_reliability` |
| P14 | Secondary close and valuation-date dealing range; bounded misstatement | Valuation | `v_alt_price_evidence`, `v_dealing_summary` |
| P15 | NAV evidence bridge (baseline unchanged; secondary steps separate) | Valuation | `v_nav_evidence_bridge` |
| P16 | Independent re-performance without DuckDB | Re-performance | `fundaudit.validation` |

Details: [`docs/methodology.md`](docs/methodology.md).

### Independent re-performance

`fundaudit validate` reads only the deliverables, the extracted statements and the raw market data. It then
re-computes each area with its own code:

| Area | Checks |
|---|---|
| Portfolio completeness | COMP-01…06, including a second PDF extraction from word coordinates |
| Portfolio valuation | VAL-01…03 |
| Price / FX decomposition | VAL-04, VAL-05 (path-dependence term EUR −0.0007) |
| NAV reconciliation | NAV-01…05 |
| Valuation date alignment | PRC-01, FX-03 |
| Missing and stale prices | PRC-02, PRC-03 |
| Historical market prices | PRC-04, PRC-05 (34 holdings where Adj Close ≠ Close; none valued at Adj Close) |
| FX conventions | FX-01, FX-02 (an inverted rate would err by ≥ 15 %), FX-04, FX-05 |
| GBP vs GBp | UNIT-01, UNIT-02 |
| Corporate actions and splits | CA-01…03 |
| Materiality | MAT-01, MAT-02 |
| Security identifier mapping | MAP-01…06 |
| Alternative price evidence | ALT-01…04 |

The full results are in `output/independent_validation.md` and on workpaper sheet `14_Independent_Validation`.

---

## Quick start

Requires Python ≥ 3.11.

```bash
pip install -e ".[dev]"
```

Live run: downloads the report, Yahoo prices, ECB rates and the secondary evidence, then tests and reports.

```bash
fundaudit run
```

Deterministic re-run from the cached sources in `data/raw` (no network):

```bash
fundaudit run --offline
```

Independent re-performance of the last run (no DuckDB needed). It needs the cached market data from
`fundaudit fetch`; without it, `validate` stops instead of reporting on missing evidence, and the published
results in `output/` stay unchanged.

```bash
fundaudit validate
```

Tests:

```bash
pytest -m "not network"
```

Dashboard:

```bash
streamlit run app/streamlit_app.py
```

Static results page (the one published on GitHub Pages), built from `output/` with the standard library only:

```bash
python scripts/build_site.py output _site
```

Or use the Makefile: `make install fetch run validate test app site`.

### Deliverables (`output/`)

| File | Content |
|---|---|
| `FundAudit_EQUITYEUROPE_20260630_workpaper.xlsx` | Lead schedule and 20 tabs: control totals, casting, valuation, **price evidence, dealing disclosures, vendor reliability**, summary, FX, NAV, NAV per share, **NAV bridge**, mapping, classification, % of NAV, exceptions, lineage, policies, methodology, **independent validation, corporate events**. Status cells colour-coded. |
| `audit_summary.md` | Memo generated from the warehouse; every number comes from a view. |
| `exceptions.csv` | Exceptions and open items log |
| `independent_valuation.csv` | Holding-level revaluation |
| `price_evidence.csv` | Secondary evidence assessment per holding without a primary close |
| `nav_evidence_bridge.csv` | NAV bridge, reported → baseline independent → including secondary evidence |
| `independent_validation.csv` / `.md` | Independent re-performance, 43 checks |
| `run_manifest.json` | Run ID, mode, package versions, config and source hashes, headline and re-performance results |

---

## Tests

161 tests in four tiers. Tests that need DuckDB skip, rather than fail, when it is not installed.

| Command | Tests | Needs |
|---|---|---|
| `pytest -m "not network and not duckdb and not integration"` | 108 | Python only |
| `pytest -m "not network and not integration"` | 137 | + DuckDB (run by CI on every push) |
| `pytest -m "not network"` | 159 | + cached sources (`fundaudit fetch`) |
| `pytest` | 161 | + live Yahoo / ECB endpoints |

| File | Scope |
|---|---|
| `test_numbers_and_isin.py` | Exact amount parsing (Decimal), ISIN check-digit algorithm |
| `test_parsers.py` | Line grammars ("3i Group", apostrophes, `&`), sub-total assignment, unparsed-line detection, note 2 k parsing |
| `test_security_master.py` | 71 valid unique ISINs, GBp conventions, manual-review notes required, Roche → ROP |
| `test_ecb.py` | ECB CSV parsing, EUR denominator guard, URL building |
| `test_evidence_parsers.py` | Form 8 disclosures: 11 date formats, pence vs pounds (marker, column header, unknown), sides, ranges, derivatives-only forms; vendor history; carry-forward detection; RNS listing |
| `test_sql_procedures.py` | **SQL views on a synthetic 3-holding fund with known answers**: price selection, post-valuation split reversal, GBp, FX holiday fallback, decomposition identity, threshold boundaries. Also **negative tests**: a wrong control total, an unmapped security or a wrong sector must FAIL. |
| `test_alt_evidence_sql.py` | Evidence tiers on the synthetic fund. Reliability uses split-reversed and pence-converted primary closes. **Negative tests**: a small sample, a disagreeing sample, a carried-forward price or a disagreeing price must not count as evidence. Also covers coverage counting primary evidence only, the NAV bridge, and severity. |
| `test_validation.py` | Validation helpers; import and re-performance **without DuckDB** (subprocess); agreement with SQL; a **wrong SQL market value must FAIL** VAL-02 and NAV-02; `validate` **refuses to run without cached market data** and leaves the published results unchanged |
| `test_site.py` | The static results page shows the published figures and all 71 holdings, and loads nothing external |
| `test_integration.py` | Real report and cached data: pages 20–25, 71 holdings, exact control totals, the **v1 baseline**, Beazley evidence, NAV bridge, corporate events, all deliverables |
| `test_live_sources.py` (`-m network`) | Re-verifies one ECB rate and one Yahoo close against the live endpoints |

### Continuous integration

`.github/workflows/ci.yml` runs three jobs:
- **On every push:** ruff lint and format check, plus the 137-test tier on Python 3.11 and 3.13.
- **On every push:** the DuckDB-free tier, with DuckDB uninstalled.
- **On manual dispatch only:** a full live engagement run. It downloads the sources, runs the pipeline and
  `validate`, runs all tests, and uploads `output/` as an artifact.

`.github/workflows/pages.yml` rebuilds the results page from `output/` and publishes it to GitHub Pages
whenever the deliverables change.

---

## Project structure

```
fundaudit/
├── .github/workflows/          ci.yml (tests, lint, format) · pages.yml (results page)
├── app/streamlit_app.py            dashboard (reads the warehouse read-only)
├── config/fundaudit.toml           engagement parameters: control totals, materiality, tolerances, SHA-256, evidence sources
├── data/
│   ├── reference/security_master.csv        analyst ticker / ISIN mapping (+ manual-review notes)
│   ├── reference/manual_price_evidence.csv  offer-consideration evidence (corroborative)
│   ├── reference/alt_evidence_targets.csv   holdings needing secondary evidence + vendor reliability sample
│   ├── reference/corporate_events.csv       identifier changes, takeover and delisting timeline
│   ├── raw/                        cached sources + provenance manifests (third-party pages not committed)
│   ├── processed/                  extracted statement tables (CSV)
│   └── warehouse/                  DuckDB database (rebuilt every run)
├── docs/  methodology.md · beazley_price_investigation.md · release_notes_v2.0.0.md
├── output/                         workpaper, memo, CSV deliverables, run manifest
├── scripts/build_site.py           static results page for GitHub Pages (standard library only)
├── src/fundaudit/
│   ├── cli.py · pipeline.py · config.py · sources.py · warehouse.py · results.py
│   ├── extract/    (pdf_reader.py, statements.py)
│   ├── market/     (yahoo.py, ecb.py, alt_evidence.py, form8.py)
│   ├── reference/  (security_master.py, isin.py)
│   ├── validation/ (reperform.py)
│   ├── reporting/  (workpaper.py, memo.py, validation_report.py)
│   └── sql/        00_macros · 10_controls · 20_market_data · 30_valuation · 35_alt_evidence · 40_nav · 50_mapping_classification · 90_exceptions
├── tests/
├── CHANGELOG.md · LICENSE · Makefile · pyproject.toml · requirements.txt
```

## Design decisions

- **Control totals are targets, never inputs.** They live in config and are only compared against figures
  re-derived from the PDF.
- **The fund's price is never its own evidence.** Missing primary prices stay visible. Secondary evidence must
  first pass a reliability test, and coverage is not forced to 100 %.
- **Two implementations.** SQL in DuckDB and pure Python with `Decimal` must agree. Each is tested with
  negative cases, so a broken check cannot pass silently.
- **Exact money.** Extracted amounts are `Decimal` and stored as DuckDB `DECIMAL(18, s)`. Footing is exact to
  the cent. Floating point is used only for prices and ratios.
- **Nothing is silently dropped.** Unparsed PDF lines, unmapped holdings, tickers without data, disclosures
  excluded by date and prices of unknown unit all surface with a reason.
- **Evidence over convenience.** Unadjusted closes, split reversal, quote-unit metadata, pinned document hash,
  and every raw response kept with timestamp and hash.
- **Policy-faithful.** Note 2 b) says "last available closing price applicable on the valuation day", so the
  test selects the last close on or before 30 June and flags stale prices.
- **Reproducible.** Every run rebuilds the warehouse from scratch. `--offline` re-performs from cached sources,
  and the run manifest pins versions and hashes.

## Limitations and possible extensions

- Yahoo Finance, the ECB and LiveCharts are free sources. A real engagement would use a licensed vendor
  (Bloomberg / LSEG) and the same FX fixing as the fund (e.g. WM/Reuters 16:00), which would remove the FX
  timing effect and close the Beazley item.
- ISIN ownership is evidenced indirectly: check digit, currency, name and price. A direct ISIN → listing lookup
  (e.g. the OpenFIGI API) would strengthen P5.
- Cash, other net assets and income receivable are agreed to the report only. Bank, broker and custodian
  confirmations and cut-off testing are out of scope.
- One sub-fund is configured. The page locator and parsers are driven by sub-fund name, so further LUXFUNDS
  sub-funds need only a config and a security master.

## Data sources and terms

- Annual report: [luxfunds.lu](https://www.luxfunds.lu/fileadmin/mediatheque/documents/lux_funds/luxfunds/0129_20260630_01A-W_ANG_LUXFUNDS.pdf)
  (printed pp. 20–25, notes pp. 128–130). Downloaded at run time and verified by SHA-256; not redistributed.
- Prices: Yahoo Finance via `yfinance`, for personal and research use. The raw price cache is not committed;
  `make fetch` recreates it, and `run_manifest.json` records the hash of the cache behind the reported results.
- FX: [ECB Data Portal API](https://data.ecb.europa.eu/help/api/data-examples), euro foreign exchange reference rates.
- Secondary evidence: [LiveCharts](https://www.livecharts.co.uk/share_prices/historic-data-BEZ-start-0)
  end-of-day history, and Takeover Code dealing disclosures and scheme announcements published on RNS
  (read via [Investegate](https://www.investegate.co.uk/company/BEZ)). The pages are not committed; the parsed
  dealings and an index with SHA-256 of every page are.
- Corporate-action evidence:
  - Roche [investor update](https://www.roche.com/investors/updates/inv-update-2026-03-16) (16 Mar 2026);
  - Zurich/Beazley scheme RNS:
    [Rule 2.7](https://www.investegate.co.uk/announcement/rns/beazley--bez/recommended-cash-offer-for-beazley-plc/9454285),
    [court sanction](https://www.investegate.co.uk/announcement/rns/beazley--bez/court-sanction-of-scheme/9785424),
    [scheme effective](https://www.investegate.co.uk/announcement/rns/beazley--bez/scheme-of-arrangement-becomes-effective/9800159),
    [cancellation](https://www.investegate.co.uk/announcement/rns/beazley--bez/cancellation-beazley-plc/9803836).
- NAV-error tolerance: CSSF Circular 24/856, which sets a range of 0.5 %–1 % of NAV for UCITS. 0.5 % is used
  here as the conservative default; a fund's own documented threshold should be obtained.

## About

Built by **Hamid Asadi**, Master's in Digital Transformation and FinTech, University of Luxembourg (expected
July 2027), as an independent portfolio project for audit and technology roles.
