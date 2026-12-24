"""Reading filings without a language model (Claude or a human reads, the program checks).

Workflow:
  1. `scripts/review_prepare.py TICKER` fetches the latest 10-K (or 20-F)
     and writes the sections as text files in data/reviewed/work/<TICKER>/.
  2. The reader collects relationships into data/reviewed/<TICKER>_<year>.json
     (quotes verbatim from the sections).
  3. `scripts/review_check.py <json>` checks the quotes with the same
     filters as extraction - the database is not touched.
  4. `scripts/ingest_reviewed.py <json>` stores them (backup first).

A 10-K is split into sections as in extraction (split_10k). 20-F and 40-F have
a different heading structure, so they are read as a single "document" section.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mgterminal.config import PROJECT_ROOT
from mgterminal.extract.llm import _evidence_mentions_target, _normalize
from mgterminal.extract.schema import MIN_EVIDENCE_CHARS, VALID_RELATION_TYPES
from mgterminal.fetch.edgar import EdgarClient, Filing
from mgterminal.parse.sections import (
    Section,
    extract_concentration_snippets,
    html_to_text,
    parse_exhibit_21,
    split_10k,
)
from mgterminal.resolve.names import canonical_key, is_generic, is_self_reference

REVIEWED_DIR = PROJECT_ROOT / "data" / "reviewed"
WORK_DIR = REVIEWED_DIR / "work"
FORMS = ("10-K", "20-F", "40-F")
# A shorter item8 is just a pointer elsewhere (XOM: "Financial Section" at the end).
MIN_ITEM8_CHARS = 5_000


def find_filing(edgar: EdgarClient, ticker: str, filing_id: str | None = None, *,
                fresh: bool = False) -> Filing:
    """Latest 10-K or 20-F (or the given filing). fresh=True fetches the list from SEC."""
    filings = edgar.list_filings(ticker, forms=FORMS, limit=4, fresh=fresh)
    if filing_id:
        filings = [f for f in filings if f.filing_id == filing_id]
    if not filings:
        raise LookupError(f"{ticker}: no 10-K or 20-F filing found")
    return filings[0]


def load_sections(edgar: EdgarClient, filing: Filing) -> tuple[list[Section], str | None]:
    """The filing's sections for reading and the Exhibit 21 HTML (if any)."""
    document = edgar.fetch_document(filing)
    if filing.form.upper().startswith(("20-F", "40-F")):
        text = html_to_text(document)
        if filing.form.upper().startswith("40-F"):
            # A 40-F is a cover page; the annual report (AIF), MD&A and financial statements are EX-99 exhibits.
            for name in edgar.exhibit_names(filing, "EX-99")[:4]:
                try:
                    text += "\n\n" + html_to_text(edgar.get(f"{filing.base_url}/{name}"))
                except Exception:  # noqa: BLE001 - one exhibit does not crash the preparation
                    continue
        sections = [Section(name="document", text=text)]
        concentration = extract_concentration_snippets(text)
        if concentration:
            sections.append(Section(name="customer_concentration", text=concentration))
        return sections, None
    exhibit = edgar.fetch_exhibit_21(filing)
    sections = split_10k(document)
    sizes = {sec.name: sec.char_count for sec in sections}
    if "item1_business" not in sizes or sizes.get("item8_financial_statements", 0) < MIN_ITEM8_CHARS:
        # The heading structure was not recognized (e.g. INTC, AMZN) or the financial statements are
        # an exhibit at the end of the filing (XOM): the whole filing as one section, so
        # the reader and the checker see all the text.
        sections = [sec for sec in sections if sec.name != "full_text_head"]
        sections.append(Section(name="document", text=html_to_text(document)))
    return sections, exhibit


def prepare(ticker: str, *, filing_id: str | None = None, fresh: bool = True,
            previous: bool = False) -> dict[str, Any]:
    """Write the sections into files for the reader. Returns a description (meta.json).

    previous=True prepares the previous year's filing (year-over-year comparison) in its own
    folder <TICKER>@<year>, so the current filing's sections are not overwritten.
    """
    with EdgarClient() as edgar:
        if previous:
            newest = find_filing(edgar, ticker, fresh=fresh)
            older = [f for f in edgar.list_filings(ticker, forms=(newest.form,), limit=4, fresh=fresh)
                     if (f.fiscal_year or 0) < (newest.fiscal_year or 0)]
            if not older:
                raise LookupError(f"{ticker}: no previous year filing found")
            filing = older[0]
        else:
            filing = find_filing(edgar, ticker, filing_id, fresh=fresh)
        sections, exhibit = load_sections(edgar, filing)
    folder = f"{ticker.upper()}@{filing.fiscal_year}" if previous else ticker.upper()
    out = WORK_DIR / folder
    out.mkdir(parents=True, exist_ok=True)
    for s in sections:
        (out / f"{s.name}.txt").write_text(s.text, encoding="utf-8")
    if exhibit:
        (out / "exhibit21.txt").write_text(parse_exhibit_21(exhibit).text, encoding="utf-8")
    meta = {
        "ticker": ticker.upper(),
        "work": folder,
        "company": filing.company_name,
        "filing_id": filing.filing_id,
        "form": filing.form,
        "fiscal_year": filing.fiscal_year,
        "report_date": filing.report_date,
        "url": filing.primary_url,
        "sections": {s.name: s.char_count for s in sections},
        "exhibit21": bool(exhibit),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


@dataclass
class Finding:
    target: str
    relation_type: str
    ok: bool
    reason: str = ""


def check_rows(rows: list[dict[str, Any]], sections: dict[str, str], company: str) -> list[Finding]:
    """The same conditions as in extraction and storage, without the database."""
    normalized = {name: _normalize(text) for name, text in sections.items()}
    out: list[Finding] = []
    for row in rows:
        target, rtype = str(row.get("target", "")), str(row.get("relation_type", ""))
        evidence = str(row.get("evidence_text", ""))
        section = str(row.get("section", ""))

        def bad(reason: str) -> None:
            out.append(Finding(target, rtype, False, reason))

        if rtype not in VALID_RELATION_TYPES:
            bad(f"unknown type {rtype!r}")
        elif section not in normalized:
            bad(f"no section {section!r} (sections: {', '.join(normalized)})")
        elif len(" ".join(evidence.split())) < MIN_EVIDENCE_CHARS:  # as in schema: whitespace collapsed
            bad("quote shorter than 20 characters")
        elif _normalize(evidence) not in normalized[section]:
            bad("quote not found verbatim in the section")
        elif not _evidence_mentions_target(evidence, target):
            bad("quote does not mention the target (use a name that appears in the quote)")
        elif is_generic(target):
            bad("target is a generic name, not a named company")
        elif is_self_reference(target) or canonical_key(target) == canonical_key(company):
            bad("target is the reporter itself")
        elif row.get("share_pct") is not None and not 0 < float(row["share_pct"]) <= 100:
            bad("share_pct is not between 0 and 100")
        else:
            out.append(Finding(target, rtype, True))
    return out


def work_sections(ticker: str) -> tuple[dict[str, str], dict[str, Any]]:
    """Prepared sections. ticker may also be a folder name (NVDA@2025)."""
    folder = WORK_DIR / ticker.upper()
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    sections = {name: (folder / f"{name}.txt").read_text(encoding="utf-8") for name in meta["sections"]}
    return sections, meta
