"""Independent validation report (CSV + Markdown)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from fundaudit.config import Config

ICON = {
    "PASS": "✅ PASS",
    "FAIL": "❌ FAIL",
    "WARN": "⚠️ WARN",
    "INFO": "ℹ️ INFO",
    "NOT_RUN": "⏸ NOT_RUN",
}


def _md_cell(text) -> str:
    return (
        str(text if text is not None and text == text else "")
        .replace("|", "\\|")
        .replace("\n", " ")
    )


def write_validation_report(
    cfg: Config, df: pd.DataFrame, output_dir: Path, run_id: str
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "independent_validation.csv"
    md_path = output_dir / "independent_validation.md"
    df.to_csv(csv_path, index=False)

    counts = df["status"].value_counts().to_dict()
    lines = [
        "# FundAudit — Independent Methodology Validation",
        "",
        f"**Fund:** {cfg.sub_fund} · **Valuation date:** {cfg.valuation_date:%d %B %Y} · **Run:** `{run_id}` · "
        f"**Generated:** {datetime.now(UTC):%Y-%m-%d %H:%M UTC}",
        "",
        "Every key calculation of the SQL audit procedures is re-performed a second time in plain Python "
        "(`decimal` arithmetic, `pandas`) from the raw inputs on disk — without DuckDB and without re-using any "
        "SQL helper — and reconciled to the SQL results. A disagreement surfaces as a failed check instead of "
        "being reproduced by shared code.",
        "",
        "**Result:** "
        + " · ".join(f"{ICON.get(k, k)} {v}" for k, v in sorted(counts.items()))
        + f" (of {len(df)} checks)",
        "",
    ]
    for area, block in df.groupby("area", sort=False):
        lines += [
            f"## {area}",
            "",
            "| ID | Objective | Procedure | Expected | Actual | Status |",
            "|---|---|---|---|---|---|",
        ]
        for r in block.itertuples():
            actual = _md_cell(r.actual) + (f" — {_md_cell(r.detail)}" if r.detail else "")
            lines.append(
                f"| {r.check_id} | {_md_cell(r.objective)} | {_md_cell(r.procedure)} | {_md_cell(r.expected)} | {actual} | {ICON.get(r.status, r.status)} |"
            )
        lines.append("")
    lines += [
        "---",
        "Statuses: PASS = re-performed result agrees; FAIL = disagreement requiring follow-up; WARN = holds with a caveat "
        "to read; INFO = evidence without pass/fail criterion; NOT_RUN = input not cached.",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return {"validation_csv": csv_path, "validation_md": md_path}
