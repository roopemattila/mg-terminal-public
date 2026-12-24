"""Extracting relationships from filing text with a language model.

The model call itself lives in the backend layer ([backends.py]), so the same logic works
with both the Anthropic API and a local Ollama model.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Iterable

from ..config import Config, get_config
from ..parse.sections import Section, chunk_section
from ..resolve.names import LEGAL_SUFFIXES, basic_normalize, strip_accents
from .backends import BackendError, ExtractionBackend, get_backend
from .schema import ExtractedRelation, ExtractionResult, Relationship

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You extract inter-company relationships from SEC 10-K filings.

Return only relationships that the text states or clearly implies. Never invent
a company, a percentage, or a quote.

relation_type is exactly one of:
  supplier   - target supplies goods/services to source
  customer   - target buys from source (includes named customers above 10% of revenue)
  competitor - target competes with source
  subsidiary - source owns or controls target (majority / consolidated)
  investment - source holds a stake in target WITHOUT control (minority
               stake, joint venture, strategic investment)
  owner      - target owns a stake in source (the other direction)

Rules:
  * source is the filing company. Always write its full name as given to you,
    never "the Company", "we", "us", "our", or "the registrant".
  * target must be a NAMED company. If the filing says only "one customer",
    "a significant customer", "certain suppliers" or similar without naming it,
    skip that relationship entirely - an unnamed party is not a node.
  * Use the target's name exactly as the filing writes it (do not expand,
    translate, or normalize it).
  * share_pct is the share of SOURCE's revenue attributable to target, in
    percent, and only when the filing states it. Otherwise null.
  * evidence_text is a verbatim quote from the provided text, long enough
    (one full sentence) that a reader can verify the claim on its own.
    Copy it character for character - do not paraphrase or shorten it.
  * confidence: 0.9+ when the relationship is stated explicitly, 0.5-0.8 when
    it is implied, below 0.5 when it is a guess. Skip anything below 0.3.
  * Ownership direction matters. "We are a major investor in X" is
    investment, not owner. "X holds a stake in us" is owner. Only use
    subsidiary when source controls or consolidates target.
  * Use investment only when the quote says source (or its subsidiary) owns
    a stake in the NAMED target: equity method, an N% interest/stake, a
    minority investment, or a joint venture where target IS the JV company.
    "X invested in us", "we sold/issued shares to X", "X owns N% of our
    stock" is owner. Not investment: positions in an investment, stock or
    bond portfolio, fund or pension plan holdings, a JV partner, a buyer or
    seller, a licensing/collaboration/royalty partner, or a subsidiary.
  * Skip generic industry commentary that names no specific company.
  * Return an empty list when the text contains no company relationships."""

USER_TEMPLATE = """Filing company: {company} (ticker {ticker}, CIK {cik})
Fiscal year: {fiscal_year}
Section: {section}

Extract every inter-company relationship stated in the section below.
Write "{company}" as the source of each relationship.

<section>
{text}
</section>"""


class RelationExtractor:
    """Builds the prompt, calls the backend and validates the result."""

    def __init__(
        self,
        config: Config | None = None,
        *,
        backend: ExtractionBackend | None = None,
    ) -> None:
        self.config = config or get_config()
        self.backend = backend or get_backend(self.config)

    @property
    def max_chunk_chars(self) -> int:
        return self.backend.max_chunk_chars

    def extract_section(
        self,
        section: Section,
        *,
        company: str,
        ticker: str | None,
        cik: int | None,
        filing_id: str,
        fiscal_year: int | None,
        retries: int = 2,
    ) -> list[Relationship]:
        """Extract relationships from one section. Long sections are split into chunks."""
        results: list[Relationship] = []
        for piece in chunk_section(section, max_chars=self.max_chunk_chars):
            extracted = self._call_backend(
                piece,
                company=company,
                ticker=ticker,
                cik=cik,
                fiscal_year=fiscal_year,
                retries=retries,
            )
            for relation in extracted.relationships:
                results.append(
                    Relationship.from_extracted(
                        relation,
                        filing_id=filing_id,
                        fiscal_year=fiscal_year,
                        section=piece.name,
                    )
                )
        return results

    def extract_sections(
        self,
        sections: Iterable[Section],
        **kwargs: object,
    ) -> list[Relationship]:
        out: list[Relationship] = []
        for section in sections:
            log.info("extracting from section %s (%s characters)", section.name, section.char_count)
            out.extend(self.extract_section(section, **kwargs))  # type: ignore[arg-type]
        return out

    # ------------------------------------------------------------------ internal

    def _call_backend(
        self,
        section: Section,
        *,
        company: str,
        ticker: str | None,
        cik: int | None,
        fiscal_year: int | None,
        retries: int,
    ) -> ExtractionResult:
        prompt = USER_TEMPLATE.format(
            company=company,
            ticker=ticker or "-",
            cik=cik or "-",
            fiscal_year=fiscal_year or "-",
            section=section.name,
            text=section.text,
        )

        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                parsed = self.backend.complete(SYSTEM_PROMPT, prompt)
                return _drop_unverifiable(parsed, section.text)
            except BackendError as exc:
                last_error = exc
                wait = 2**attempt
                log.warning("backend error (%s), retrying in %s s", exc, wait)
                time.sleep(wait)
            except Exception as exc:  # validation error etc.
                last_error = exc
                log.warning("extraction failed for section %s: %s", section.name, exc)
                time.sleep(1)

        log.error("section %s skipped: %s", section.name, last_error)
        return ExtractionResult()


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _evidence_mentions_target(evidence: str, target: str) -> bool:
    """Does the quote mention the company it supposedly proves?

    The model readily attaches a genuine quote to the wrong target: it picks
    "Our current competitors include: - suppliers of hardware..." and attaches
    it to Broadcom, although the quote does not name Broadcom at all. The quote then
    proves nothing, so the row is rejected.
    """
    haystack = _normalize(strip_accents(evidence))  # the target's tokens are accent-free
    tokens = [
        word
        for word in basic_normalize(target).split()
        if len(word) >= 3 and word not in LEGAL_SUFFIXES
    ]
    if not tokens:
        # The name has no distinctive part. "AT&T" qualifies if it appears in the quote
        # as such as a whole word; two-letter names ("SK", "BT") are
        # too ambiguous to verify.
        name = target.strip()
        return len(name) >= 3 and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", evidence) is not None
    return any(token in haystack for token in tokens)


def _drop_unverifiable(result: ExtractionResult, source_text: str) -> ExtractionResult:
    """Drop rows that cannot be checked against the source text.

    Two conditions, both required:
      1. The quote is found verbatim in the section (not invented).
      2. The quote mentions the target company (proves exactly this link).

    These filters are why even a weaker local model is
    usable: noise is removed before the database.
    """
    haystack = _normalize(source_text)
    kept: list[ExtractedRelation] = []
    for relation in result.relationships:
        needle = _normalize(relation.evidence_text)
        if needle not in haystack:
            log.debug("dropped row, quote not found: %s", relation.target)
            continue
        if not _evidence_mentions_target(relation.evidence_text, relation.target):
            log.debug(
                "dropped row, quote does not mention the target %r", relation.target
            )
            continue
        kept.append(relation)
    return ExtractionResult(relationships=kept)
