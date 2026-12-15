import pandas as pd
import pytest

from fundaudit.reference.security_master import (
    SecurityMasterError,
    load_manual_evidence,
    load_security_master,
    validate_security_master,
)


def test_security_master_loads_and_isins_valid(cfg):
    master = load_security_master(cfg.security_master)
    assert len(master) == 71
    assert master["isin_checksum_valid"].all(), master.loc[
        ~master["isin_checksum_valid"], "isin"
    ].tolist()
    assert master["isin"].is_unique
    assert master["yahoo_ticker"].is_unique


def test_manual_review_rows_have_notes(cfg):
    master = load_security_master(cfg.security_master)
    manual = master[master["mapping_method"] == "ANALYST_MANUAL_REVIEW"]
    assert set(manual["pdf_description"]) == {"Roche Holding Ltd Partizsch", "Beazley Plc"}
    assert manual["manual_review_note"].notna().all()


def test_gbp_lines_quoted_in_pence(cfg):
    master = load_security_master(cfg.security_master)
    gbp = master[master["currency"] == "GBP"]
    assert (gbp["quote_currency"] == "GBp").all()
    assert (gbp["price_multiplier"] == 0.01).all()


def test_roche_maps_to_participation_certificate(cfg):
    master = load_security_master(cfg.security_master).set_index("pdf_description")
    roche = master.loc["Roche Holding Ltd Partizsch"]
    assert roche["yahoo_ticker"] == "ROP.SW"
    assert roche["isin"] == "CH1499059983"


def _row(**kw):
    base = {
        "currency": "EUR",
        "pdf_description": "X",
        "isin": "DE0007164600",
        "yahoo_ticker": "X.DE",
        "exchange_mic": "XETR",
        "quote_currency": "EUR",
        "price_multiplier": 1.0,
        "domicile_iso2": "DE",
        "domicile_name": "Germany",
        "sector": "Technologies",
        "mapping_method": "ANALYST",
        "manual_review_note": None,
    }
    base.update(kw)
    return base


def test_validation_rejects_duplicates():
    df = pd.DataFrame([_row(), _row(isin="FR0000120628")])
    with pytest.raises(SecurityMasterError, match="duplicate"):
        validate_security_master(df)


def test_validation_requires_note_for_manual_review():
    df = pd.DataFrame([_row(mapping_method="ANALYST_MANUAL_REVIEW")])
    with pytest.raises(SecurityMasterError, match="without note"):
        validate_security_master(df)


def test_manual_evidence_file(cfg):
    ev = load_manual_evidence(cfg.manual_evidence)
    beazley = ev[ev["pdf_description"] == "Beazley Plc"].iloc[0]
    assert beazley["evidence_type"] == "OFFER_CONSIDERATION"
    assert beazley["value"] == pytest.approx(13.10)
    assert beazley["url"].startswith("https://")
