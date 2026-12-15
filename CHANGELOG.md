# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [2.1.0] - 2026-12-15

No change to any reported figure. The deliverables in `output/` are those of the 2.0.0 run.

### Added
- **Online results page** (`scripts/build_site.py`, `.github/workflows/pages.yml`). A static page with the NAV
  bridge, the open Beazley item, all 71 holdings and the 43 re-performance checks. It is built only from the
  committed deliverables, with the standard library, and published to GitHub Pages.
- Tests for the results page and for `validate` without cached market data (161 tests in total).
- `make format` and `make site` targets.

### Fixed
- `fundaudit validate` on a fresh clone, where the Yahoo Finance cache is not committed, no longer reports on
  missing evidence. It used to return 7 FAILs, pass several checks vacuously (for example "0 stale prices"
  with no prices loaded) and overwrite the published `independent_validation.csv/.md`. It now names the
  missing files, points to `fundaudit fetch`, exits with code 2 and leaves `output/` untouched.

### Changed
- Code formatted with `ruff format` (line length 100). A check of the syntax trees confirmed the formatting
  changed no code. CI now also checks formatting.
- Lint rules extended to pycodestyle, isort, pyupgrade and bugbear. Fixes are mechanical: `datetime.UTC`,
  sorted imports, a duplicate set entry and unquoted annotations.
- README opens with a short summary, the results page link and the author.

## [2.0.0] - 2026-12-15

Final portfolio release. The V1 results are preserved exactly:
- reported NAV EUR 334,577,833.77
- independent NAV EUR 334,529,264.96
- difference EUR −48,568.81 (−0.0145 %)
- 70/71 holdings priced from the primary source; coverage 98.95 %
- 699 market price observations

### Added
- **Price evidence hierarchy** (PRIMARY / SECONDARY / NONE). Headline coverage counts primary evidence only.
  The fund-implied price is never treated as evidence.
- **Secondary price evidence** for holdings the primary source cannot price (`market/alt_evidence.py`,
  `sql/35_alt_evidence.sql`):
  - secondary end-of-day vendor (LiveCharts), with a reliability test against the primary source on every
    other LSE holding (13/13 agree) and detection of carried-forward rows;
  - UK Takeover Code dealing disclosures (Forms 8.3 / 8.5 / 8 (DD), RNS via Investegate). A parser
    (`market/form8.py`) normalises pence and pounds and bounds the possible misstatement with the prices
    actually dealt on the valuation date;
  - every page cached with its SHA-256 (`data/raw/evidence/alt_evidence.manifest.json`).
- **Beazley Plc investigation** (`docs/beazley_price_investigation.md`):
  - acquisition and delisting timeline from primary RNS announcements;
  - sources tried and why each was or was not used;
  - exact Bloomberg, LSEG Workspace, LSEG Data Library and Datastream retrieval steps to close the exception.
- **Corporate-events register** (`data/reference/corporate_events.csv`): Roche instrument exchange and the
  Zurich/Beazley scheme timeline.
- **NAV evidence bridge** (`v_nav_evidence_bridge`): the baseline independent NAV is unchanged, and the
  secondary evidence and the misstatement range are shown as separate steps.
- **Independent re-performance** (`fundaudit.validation`, `fundaudit validate`):
  - a second implementation in pure Python and `Decimal`, with no DuckDB;
  - 43 checks across 13 areas: completeness (including a second PDF extraction from word coordinates),
    valuation, decomposition, NAV, valuation-date alignment, missing and stale prices, historical prices, FX
    conventions, GBP vs GBp, corporate actions and splits, materiality, identifier mapping and alternative
    evidence;
  - writes `output/independent_validation.{csv,md}`.
- Workpaper grows from 15 to 21 sheets: 3b Price evidence, 3c Dealing disclosures, 3d Vendor reliability,
  6c NAV bridge, 14 Independent validation and 15 Corporate events. The Lead sheet adds evidence tiers,
  vendor reliability, the bounded misstatement and the re-performance result.
- Memo sections: NAV evidence bridge, price evidence where the primary source has no history (with the
  timeline), and independent re-performance.
- Dashboard tabs: *Price evidence (Beazley)*, which charts the prices dealt on the valuation date against the
  fund-implied price, and *Independent validation*. The NAV tab now shows the evidence bridge.
- Deliverables `price_evidence.csv` and `nav_evidence_bridge.csv`.
- Tests (77 → 157):
  - Form 8 and vendor-page parsers;
  - evidence-tier SQL on the synthetic fund, including negative cases: an unreliable vendor, a too-small
    sample, a carried-forward price and a disagreeing price must not count as evidence;
  - validation helpers;
  - an import check without DuckDB;
  - re-performance from the deliverables in a process without DuckDB;
  - a negative test where a wrong SQL market value must make the re-performance FAIL;
  - V1 baseline regression.
- `duckdb` pytest marker. Tests that need DuckDB skip, rather than error, when it is not installed.
- GitHub Actions CI with three jobs:
  - lint and tests on Python 3.11 and 3.13;
  - a tier with DuckDB uninstalled;
  - an optional, manually triggered full engagement run on live sources.
- `CHANGELOG.md`, release notes, and Makefile targets `validate`, `test-unit`, `test-no-duckdb` and `lint`.
  Ruff is configured to pyflakes and syntax rules.

### Changed
- Beazley exception: severity **MEDIUM → LOW**, kept **OPEN**. The secondary evidence agrees (LiveCharts
  close 1,287.00p equals the fund price) and the dealing range bounds the error to EUR −4,297.88 … +655.25,
  below the clearly-trivial threshold of EUR 83,644.46. The exception closes only when a licensed-terminal
  close is filed.
- `fundaudit fetch` also downloads the secondary evidence. `fundaudit run` prints the evidence tiers and the
  re-performance summary.
- `run_manifest.json` records the re-performance summary.

### Fixed
- Workpaper: date columns are formatted as dates, and nullable boolean columns are shown as Y/N.

## [1.0.0] - 2026-12-14

First release:
- PDF extraction of the statements (printed pages 20–25) and accounting policies;
- security master with ISIN and ticker mapping;
- Yahoo Finance unadjusted closes and ECB reference rates;
- DuckDB SQL audit procedures: control totals, casting, price testing, FX, NAV, mapping, classification,
  exceptions;
- 15-sheet Excel workpaper, Markdown memo and Streamlit dashboard;
- 77 tests.
