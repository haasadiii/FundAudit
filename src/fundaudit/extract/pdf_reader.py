"""Low-level PDF access: text lines per page with printed page numbers.

Pages are located by their *content* (sub-fund name + statement title in the
page header), not by hard-coded PDF indices. The printed page number found in
the header ("Annual report 23") is kept for every extracted line so that each
figure can be traced back to the exact page and line of the source document.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pdfplumber

_PRINTED_PAGE_RE = re.compile(r"^Annual report (\d+)$")


def normalise_text(text: str) -> str:
    """NFC-normalise and replace typographic quotes/dashes with ASCII forms."""
    text = unicodedata.normalize("NFC", text)
    return (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("–", "-")
        .replace(" ", " ")
    )


@dataclass(frozen=True)
class PageText:
    pdf_index: int           # 0-based index in the PDF file
    printed_page: int | None  # page number printed in the header
    lines: tuple[str, ...]   # normalised, non-empty text lines

    @property
    def header(self) -> tuple[str, ...]:
        return self.lines[:4]

    def is_section(self, sub_fund: str, title_prefix: str) -> bool:
        head = [line.strip() for line in self.header]
        return (
            len(head) >= 3
            and head[1] == sub_fund
            and head[2].startswith(title_prefix)
        )


def read_pages(pdf_path: Path) -> list[PageText]:
    pages: list[PageText] = []
    with pdfplumber.open(pdf_path) as pdf:
        for index, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            lines = tuple(
                normalise_text(line).strip() for line in text.splitlines() if line.strip()
            )
            printed = None
            if lines:
                match = _PRINTED_PAGE_RE.match(lines[0])
                if match:
                    printed = int(match.group(1))
            pages.append(PageText(pdf_index=index, printed_page=printed, lines=lines))
    return pages


def find_section_pages(pages: list[PageText], sub_fund: str, title_prefix: str) -> list[PageText]:
    """All pages whose header names ``sub_fund`` and starts with ``title_prefix``."""
    return [p for p in pages if p.is_section(sub_fund, title_prefix)]


def pages_by_printed_number(pages: list[PageText], numbers: tuple[int, ...] | list[int]) -> list[PageText]:
    wanted = set(numbers)
    return [p for p in pages if p.printed_page in wanted]
