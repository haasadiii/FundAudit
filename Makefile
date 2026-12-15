.PHONY: install fetch run run-offline validate test test-unit test-no-duckdb test-all lint format site app clean

install:            ## install package + dev dependencies
	pip install -e ".[dev]"

fetch:              ## download annual report, Yahoo prices, ECB rates and secondary price evidence into data/raw
	python -m fundaudit fetch

run:                ## live run: fetch sources, extract, test, write deliverables
	python -m fundaudit run

run-offline:        ## deterministic re-run from cached sources
	python -m fundaudit run --offline

validate:           ## independent re-performance of the last run (pure Python, no DuckDB)
	python -m fundaudit validate

test:               ## offline test suite (unit, SQL on the synthetic fund, integration on cached sources)
	pytest -m "not network"

test-unit:          ## no cached sources needed (what CI runs on every push)
	pytest -m "not network and not integration"

test-no-duckdb:     ## tier for a reviewer without DuckDB: parsers, validation helpers, PDF extraction
	pytest -m "not network and not duckdb"

test-all:           ## includes live re-verification against ECB and Yahoo
	pytest

lint:               ## lint and check formatting
	ruff check src tests app scripts
	ruff format --check src tests app scripts

format:             ## apply the formatter
	ruff format src tests app scripts

site:               ## build the static results page into _site/
	python scripts/build_site.py output _site

app:                ## Streamlit dashboard
	streamlit run app/streamlit_app.py

clean:
	rm -rf data/warehouse/*.duckdb .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
