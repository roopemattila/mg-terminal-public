"""Sectioning a 10-K filing.

The HTML is converted to text and split at the Item headings. In addition,
the paragraphs discussing customer concentration (customers over 10%)
are extracted separately, because they are often in the notes to the financial statements.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

# 10-K files are XHTML; lxml reads them correctly, so the warning is pointless.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# Sections of interest for relationship extraction.
ITEM_PATTERNS: dict[str, str] = {
    "item1_business": r"item\s*1\s*[.\-:—]?\s*business",
    "item1a_risk_factors": r"item\s*1a\s*[.\-:—]?\s*risk\s*factors",
    "item7_mdna": (
        r"item\s*7\s*[.\-:—]?\s*management.s\s+discussion"
    ),
    "item8_financial_statements": (
        r"item\s*8\s*[.\-:—]?\s*financial\s+statements"
    ),
}

# The start of the next section, used as the end point of each section. The heading is
# at the start of a line; without this restriction an in-text reference ("... see Item 8.")
# would cut the section off right at its start.
NEXT_ITEM = r"(?m)^\s{0,8}item\s*\d{1,2}\s*[ab]?\s*[.\-:—]"

# Customer concentration is mentioned around these phrases.
CONCENTRATION_HINTS = [
    r"accounted for (?:approximately )?\d{1,2}(?:\.\d)?%\s+of\s+(?:our\s+|total\s+|net\s+)*revenue",
    r"represented (?:approximately )?\d{1,2}(?:\.\d)?%\s+of\s+(?:our\s+|total\s+|net\s+)*(?:revenue|sales)",
    r"concentration[s]? of (?:credit )?risk",
    r"(?:one|two|three|no) customer[s]? accounted for",
    r"major customers",
    r"10%\s+of\s+(?:our\s+)?(?:total\s+)?(?:net\s+)?(?:revenue|sales)",
]

MIN_SECTION_CHARS = 500


@dataclass
class Section:
    """One section of a filing, ready for the language model."""

    name: str
    text: str

    @property
    def char_count(self) -> int:
        return len(self.text)


def html_to_text(html: str) -> str:
    """Convert HTML to readable text and normalize whitespace."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()

    # Table cells are separated with a tab so rows do not mix with each other.
    for cell in soup.find_all(["td", "th"]):
        cell.append(" | ")
    for row in soup.find_all(["tr", "p", "div", "br", "li"]):
        row.append("\n")

    text = soup.get_text()
    text = text.replace("\xa0", " ").replace("’", "'").replace("—", "-")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _find_section(text: str, pattern: str) -> str | None:
    """Find a section. Table-of-contents hits are skipped by length."""
    lowered = text.lower()
    candidates = [m.start() for m in re.finditer(pattern, lowered)]
    if not candidates:
        return None

    best = ""
    for start in candidates:
        next_match = re.search(NEXT_ITEM, lowered[start + 20 :])
        end = start + 20 + next_match.start() if next_match else len(text)
        chunk = text[start:end].strip()
        if len(chunk) > len(best):
            best = chunk
    return best if len(best) >= MIN_SECTION_CHARS else None


def extract_concentration_snippets(text: str, *, window: int = 1200) -> str | None:
    """Extract paragraphs that mention a customer's share of revenue."""
    lowered = text.lower()
    spans: list[tuple[int, int]] = []
    for hint in CONCENTRATION_HINTS:
        for match in re.finditer(hint, lowered):
            start = max(0, match.start() - window // 2)
            end = min(len(text), match.end() + window // 2)
            spans.append((start, end))

    if not spans:
        return None

    # Merge overlapping ranges so the same text is not repeated.
    spans.sort()
    merged: list[list[int]] = [list(spans[0])]
    for start, end in spans[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    return "\n\n[...]\n\n".join(text[s:e].strip() for s, e in merged)


def split_10k(html: str) -> list[Section]:
    """Split a 10-K filing into the sections of interest."""
    text = html_to_text(html)
    sections: list[Section] = []

    for name, pattern in ITEM_PATTERNS.items():
        chunk = _find_section(text, pattern)
        if chunk:
            sections.append(Section(name=name, text=chunk))

    concentration = extract_concentration_snippets(text)
    if concentration:
        sections.append(Section(name="customer_concentration", text=concentration))

    if not sections:
        # Fallback: if the heading structure is not recognized, the beginning is used.
        sections.append(Section(name="full_text_head", text=text[:120_000]))

    return sections


def parse_exhibit_21(html: str) -> Section:
    """Exhibit 21 is a short list of subsidiaries, handled as its own section."""
    return Section(name="exhibit21_subsidiaries", text=html_to_text(html))


def chunk_section(section: Section, *, max_chars: int = 60_000, overlap: int = 1_000) -> list[Section]:
    """Split a section too long for the language model into suitable chunks."""
    if section.char_count <= max_chars:
        return [section]

    chunks: list[Section] = []
    start = 0
    index = 1
    while start < section.char_count:
        end = min(start + max_chars, section.char_count)
        chunks.append(Section(name=f"{section.name}#{index}", text=section.text[start:end]))
        if end >= section.char_count:
            break
        start = end - overlap
        index += 1
    return chunks
