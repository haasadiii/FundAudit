"""Security master (analyst-maintained ticker / identifier mapping).

The annual report lists holdings by currency and free-text description only —
no ISINs. The security master maps each (currency, description) to an ISIN,
a Yahoo Finance ticker and quoting conventions. Every mapping is later
*evidenced* in the warehouse (``v_mapping_verification``): quote currency,
issuer-name similarity, price agreement on the valuation date and ISIN
check digit. Rows that needed human judgement carry ``ANALYST_MANUAL_REVIEW``
and a dated note explaining the evidence.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pandas as pd

from fundaudit.reference.isin import is_valid_isin

REQUIRED = [
    "currency",
    "pdf_description",
    "isin",
    "yahoo_ticker",
    "exchange_mic",
    "quote_currency",
    "price_multiplier",
    "domicile_iso2",
    "domicile_name",
    "sector",
    "mapping_method",
    "manual_review_note",
]
METHODS = {"ANALYST", "ANALYST_MANUAL_REVIEW"}


class SecurityMasterError(ValueError):
    pass


def _nfc(value):
    return (
        unicodedata.normalize("NFC", value).replace("’", "'") if isinstance(value, str) else value
    )


def load_security_master(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise SecurityMasterError(f"security master missing columns: {missing}")
    for col in df.columns:
        df[col] = df[col].map(_nfc).str.strip()
    df["price_multiplier"] = pd.to_numeric(df["price_multiplier"], errors="raise")
    df["manual_review_note"] = df["manual_review_note"].replace("", None)
    df["isin_checksum_valid"] = df["isin"].map(is_valid_isin)
    df["isin_country"] = df["isin"].str[:2]
    validate_security_master(df)
    return df


def validate_security_master(df: pd.DataFrame) -> None:
    problems = []
    dup = df.duplicated(["currency", "pdf_description"], keep=False)
    if dup.any():
        problems.append(
            f"duplicate (currency, description): {df.loc[dup, 'pdf_description'].tolist()}"
        )
    if df["isin"].duplicated().any():
        problems.append(f"duplicate ISINs: {df.loc[df['isin'].duplicated(), 'isin'].tolist()}")
    bad_method = ~df["mapping_method"].isin(METHODS)
    if bad_method.any():
        problems.append(
            f"unknown mapping_method: {df.loc[bad_method, 'mapping_method'].unique().tolist()}"
        )
    needs_note = (df["mapping_method"] == "ANALYST_MANUAL_REVIEW") & df["manual_review_note"].isna()
    if needs_note.any():
        problems.append(
            f"manual review without note: {df.loc[needs_note, 'pdf_description'].tolist()}"
        )
    if (df["price_multiplier"] <= 0).any():
        problems.append("non-positive price_multiplier")
    if problems:
        raise SecurityMasterError("; ".join(problems))


def load_manual_evidence(path: Path) -> pd.DataFrame:
    cols = [
        "pdf_description",
        "currency",
        "evidence_type",
        "value",
        "value_currency",
        "evidence_date",
        "source",
        "url",
        "note",
        "prepared_on",
    ]
    if not Path(path).exists():
        return pd.DataFrame(columns=cols)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    for col in df.columns:
        df[col] = df[col].map(_nfc).str.strip()
    df["value"] = pd.to_numeric(df["value"], errors="raise")
    return df[cols]
