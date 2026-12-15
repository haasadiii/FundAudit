# FundAudit v2.0.0: final portfolio release

Independent re-performance of the 30 June 2026 portfolio valuation and NAV of **LUXFUNDS – EQUITY EUROPE**
(Luxembourg UCITS), built from the audited annual report, Yahoo Finance closes and ECB reference rates.
v2 completes the market price verification and adds a second, DuckDB-free implementation that re-performs
the whole method.

> Independent technical portfolio project. It is not an audit and expresses no audit opinion.

## Results

| | v1.0.0 | v2.0.0 |
|---|---|---|
| Control totals (5) | 5/5 to the cent | 5/5 to the cent |
| Independent NAV | EUR 334,529,264.96 | EUR 334,529,264.96 (unchanged baseline) |
| NAV difference | EUR −48,568.81 (−0.0145 %) | EUR −48,568.81 (−0.0145 %) |
| Primary-source price coverage | 70/71 · 98.95 % | 70/71 · 98.95 % (not forced to 100 %) |
| Beazley Plc (1.01 % of NAV) | Not verified, offer-price test only, **MEDIUM** | Secondary evidence **agrees**; error bounded to EUR −4,297.88 … +655.25, **LOW**, still **open** |
| Independent NAV incl. secondary evidence | n/a | EUR 334,527,589.14 (supplementary) |
| Independent re-performance | n/a | 43 checks: 42 PASS, 1 WARN, 0 FAIL |
| Workpaper sheets | 15 | 21 |
| Tests | 77 | 157 |

## Beazley Plc

Beazley was listed and trading on 30 June 2026. It was acquired by Zurich by scheme of arrangement:
- Rule 2.7 announcement 02-Mar-2026;
- last day of dealings 30-Sep-2026;
- cancellation 02-Oct-2026.

Yahoo no longer holds its history. v2 tests the price with two independent kinds of evidence:

1. **Secondary vendor close:** LiveCharts 1,287.00p, volume 1,070,010. The same vendor was first tested on the
   13 other LSE holdings it covers and agrees with the primary source on all 13.
2. **Prices actually dealt on 30 June:** 16 Takeover Code disclosures by 15 parties (Forms 8.3, 8.5, 8 (DD),
   including Zurich), 148 dealing lines, range 1,285.36p to 1,287.25p. The fund price of 1,287.00p lies inside it.

The fund's own price is never used as evidence. The exception stays open until the LSE official close is
filed from a licensed terminal. The exact steps are in [`docs/beazley_price_investigation.md`](beazley_price_investigation.md).

## Independent re-performance

`fundaudit validate` re-computes the method in pure Python and `Decimal`, independently of the SQL warehouse.
It covers:
- completeness, including a second PDF extraction from word coordinates;
- valuation, price/FX decomposition and NAV;
- valuation-date alignment, missing and stale prices, and historical prices;
- FX conventions and GBP vs GBp;
- corporate actions and splits;
- materiality, identifier mapping and alternative evidence.

It needs only the deliverables, so a reviewer without DuckDB can run it.

The one WARN is informational. TotalEnergies went ex-dividend (EUR 0.85) on the valuation date: about
EUR 77,191 receivable on 90,813 shares. Confirm it is within *income receivable on portfolio*
(EUR 271,332.74) using the custodian's income report.

## Test tiers

| Command | Tests | Needs |
|---|---|---|
| `pytest -m "not network and not duckdb and not integration"` | 104 | Python only |
| `pytest -m "not network and not integration"` | 133 | + DuckDB (CI runs this) |
| `pytest -m "not network"` | 155 | + cached sources (`fundaudit fetch`) |
| `pytest` | 157 | + live Yahoo / ECB endpoints |

## Upgrading from 1.0.0

```bash
pip install -e ".[dev]"
```
```bash
fundaudit fetch
```
```bash
fundaudit run --offline
```
```bash
fundaudit validate
```

`fundaudit fetch` downloads the secondary evidence, which is new in v2.

## Data and terms

The annual report, Yahoo prices, vendor pages and RNS pages are third-party content. They are not committed;
`fundaudit fetch` re-creates them, and their SHA-256 hashes are kept in the manifests under `data/raw/`.

## Publishing this release on GitHub

These commands are for the maintainer and are not run by the pipeline. First, initialise the repository and commit:

```bash
git init -b main
```
```bash
git add -A
```
```bash
git commit -m "FundAudit v2.0.0"
```

Then create an empty repository on GitHub and push to it, replacing `<user>` with your GitHub account:

```bash
git remote add origin https://github.com/<user>/fundaudit.git
```
```bash
git push -u origin main
```

Finally, tag the release and publish it with these notes:

```bash
git tag -a v2.0.0 -m "FundAudit v2.0.0"
```
```bash
git push origin v2.0.0
```
```bash
gh release create v2.0.0 --title "FundAudit v2.0.0" --notes-file docs/release_notes_v2.0.0.md
```
