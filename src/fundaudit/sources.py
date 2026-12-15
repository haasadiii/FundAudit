"""Acquisition of the audited annual report with integrity checks.

The report is downloaded once from the issuer's website, hashed (SHA-256) and
compared to the hash pinned in the engagement configuration. A mismatch stops
the pipeline: the audit trail must always point at one immutable document.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from fundaudit.config import Config
from fundaudit.utils.files import read_json, sha256_file, write_json
from fundaudit.utils.http import make_session

log = logging.getLogger(__name__)


class SourceIntegrityError(RuntimeError):
    """Raised when a source document does not match its pinned fingerprint."""


def _manifest_path(cfg: Config) -> Path:
    return cfg.annual_report.local_path.with_suffix(".manifest.json")


def ensure_annual_report(cfg: Config, offline: bool = False) -> dict:
    """Make sure the annual report PDF is present and verified.

    Returns a provenance record (url, local path, sha256, retrieval timestamp).
    """
    src = cfg.annual_report
    path = src.local_path
    manifest_path = _manifest_path(cfg)

    if not path.exists():
        if offline:
            raise FileNotFoundError(
                f"Annual report not found at {path}. Run `fundaudit fetch` (online) first."
            )
        log.info("Downloading annual report from %s", src.url)
        session = make_session()
        response = session.get(src.url, timeout=120)
        response.raise_for_status()
        if not response.content.startswith(b"%PDF"):
            raise SourceIntegrityError(f"Downloaded content from {src.url} is not a PDF")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
        write_json(
            manifest_path,
            {
                "url": src.url,
                "retrieved_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "http_status": response.status_code,
                "content_type": response.headers.get("Content-Type"),
                "bytes": len(response.content),
                "last_modified": response.headers.get("Last-Modified"),
            },
        )

    digest = sha256_file(path)
    if src.sha256_pinned and digest != src.sha256:
        raise SourceIntegrityError(
            f"SHA-256 mismatch for {path.name}: expected {src.sha256}, got {digest}. "
            "The source document changed — re-scope before testing."
        )
    if not src.sha256_pinned:
        log.warning("Annual report hash is not pinned in config; observed sha256=%s", digest)

    record = read_json(manifest_path) if manifest_path.exists() else {"url": src.url}
    record.update(
        {
            "local_path": str(path.relative_to(cfg.root))
            if path.is_relative_to(cfg.root)
            else str(path),
            "sha256": digest,
            "sha256_pinned": src.sha256_pinned,
            "bytes": path.stat().st_size,
        }
    )
    return record
