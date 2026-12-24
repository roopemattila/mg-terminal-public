"""Pipeline: fetch -> sectioning -> extraction -> name resolution -> storage."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterable

from .config import Config, get_config
from .extract.llm import RelationExtractor
from .extract.prefilter import prefilter_section
from .extract.schema import MIN_EVIDENCE_CHARS, Relationship
from .fetch.edgar import EdgarClient, Filing
from .parse.exhibit21 import Subsidiary, parse_subsidiaries
from .parse.sections import parse_exhibit_21, split_10k
from .resolve.names import CompanyResolver, canonical_key, is_generic, is_self_reference
from .store.db import Store

log = logging.getLogger(__name__)


@dataclass
class FilingResult:
    """Result of processing one filing."""

    ticker: str
    filing_id: str
    fiscal_year: int | None
    sections: int = 0
    extracted: int = 0
    stored: int = 0
    dropped: int = 0
    replaced: int = 0
    skipped: bool = False
    error: str | None = None
    companies: list[str] = field(default_factory=list)


class Pipeline:
    """Assembles the modules into one run."""

    def __init__(
        self,
        *,
        config: Config | None = None,
        edgar: EdgarClient | None = None,
        extractor: RelationExtractor | None = None,
        store: Store | None = None,
    ) -> None:
        self.config = config or get_config()
        self.edgar = edgar or EdgarClient(self.config)
        self.extractor = extractor or RelationExtractor(self.config)
        self.store = store or Store(config=self.config)
        self.resolver = CompanyResolver()
        self._sec_titles: dict[str, dict[str, Any]] | None = None
        self._load_known_companies()

    def close(self) -> None:
        self.edgar.close()
        self.store.close()

    def __enter__(self) -> Pipeline:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------- name support

    def _load_known_companies(self) -> None:
        """Prefill the resolver with database entities so runs accumulate.

        load() rather than register(): database rows are already separate entities
        with their own ids, so they need not be compared with each other.
        register() ran a fuzzy lookup against all previous ones for each, which
        took over 20 minutes at the start of every batch with 14,000 companies.
        """
        for row in self.store.companies():
            self.resolver.load(
                row["name"],
                ticker=row.get("ticker"),
                cik=row.get("cik"),
                sector=row.get("sector"),
                company_id=row["id"],
            )

    def _sec_title_index(self) -> dict[str, dict[str, Any]]:
        """Normalized name -> SEC ticker and CIK.

        This way "Taiwan Semiconductor Manufacturing Company" extracted from text
        gets the right CIK without a separate lookup.
        """
        if self._sec_titles is None:
            index: dict[str, dict[str, Any]] = {}
            for entry in self.edgar.ticker_map().values():
                index.setdefault(canonical_key(entry["title"]), entry)
            self._sec_titles = index
        return self._sec_titles

    def _resolve_name(self, name: str, *, ticker: str | None = None, cik: int | None = None):
        if ticker is None and cik is None:
            hit = self._sec_title_index().get(canonical_key(name))
            if hit:
                ticker, cik = hit["ticker"], hit["cik"]
        return self.resolver.resolve(name, ticker=ticker, cik=cik)

    # ------------------------------------------------------------ processing

    def process_filing(self, filing: Filing, *, force: bool = False) -> FilingResult:
        result = FilingResult(
            ticker=filing.ticker or str(filing.cik),
            filing_id=filing.filing_id,
            fiscal_year=filing.fiscal_year,
        )

        if not force and self.store.is_filing_processed(filing.filing_id):
            log.info("skipping already processed filing %s", filing.filing_id)
            result.skipped = True
            return result

        try:
            document = self.edgar.fetch_document(filing)
            sections = split_10k(document)

            # Risk factor pre-filter (MGT_PREFILTER=1, off by default).
            # Applies only to the item1a_risk_factors section; customer concentration and
            # Exhibit 21 always bypass it (prefilter_section checks).
            sections = [
                prefilter_section(
                    section,
                    enabled=self.config.prefilter,
                    company=filing.company_name,
                    window=self.config.prefilter_window,
                )
                for section in sections
            ]

            # Exhibit 21 is a table, not prose. Rule-based parsing
            # is complete and takes milliseconds; with the language model Comcast's
            # 1487 subsidiaries took over half an hour and stayed incomplete.
            subsidiaries: list[Relationship] = []
            exhibit = self.edgar.fetch_exhibit_21(filing)
            if exhibit:
                text = parse_exhibit_21(exhibit).text
                rows = parse_subsidiaries(text, parent_name=filing.company_name)
                if rows:
                    subsidiaries = self._subsidiary_relationships(rows, filing)
                    log.info("Exhibit 21: %s subsidiaries parsed", len(rows))
                else:
                    # The exhibit is not in table form; the language model as fallback.
                    sections.append(parse_exhibit_21(exhibit))

            result.sections = len(sections) + (1 if subsidiaries else 0)
            log.info(
                "%s %s: %s sections",
                filing.ticker,
                filing.fiscal_year,
                [s.name for s in sections],
            )

            relationships = self.extractor.extract_sections(
                sections,
                company=filing.company_name,
                ticker=filing.ticker,
                cik=filing.cik,
                filing_id=filing.filing_id,
                fiscal_year=filing.fiscal_year,
            )
            relationships.extend(subsidiaries)
            result.extracted = len(relationships)
            if force:
                # Replace the filing's earlier rows instead of adding next to them.
                result.replaced = self.store.delete_filing_relationships(filing.filing_id)
            result.stored, result.dropped = self._store_relationships(relationships, filing)

            self.store.record_filing(
                filing_id=filing.filing_id,
                cik=filing.cik,
                ticker=filing.ticker,
                form=filing.form,
                filing_date=filing.filing_date,
                report_date=filing.report_date,
                fiscal_year=filing.fiscal_year,
                url=filing.primary_url,
            )
        except Exception as exc:  # noqa: BLE001 - one filing does not crash the whole run
            log.exception("processing filing %s failed", filing.filing_id)
            result.error = str(exc)

        return result

    def _subsidiary_relationships(
        self, rows: list[Subsidiary], filing: Filing
    ) -> list[Relationship]:
        """Turn parsed rows into relationships without a language model.

        The evidence is the exhibit row as such, so it appears verbatim
        in the source. Confidence is 1.0: rule-based parsing does not guess.
        """
        made: list[Relationship] = []
        for row in rows:
            evidence = row.evidence
            if len(evidence) < MIN_EVIDENCE_CHARS:
                # A short row needs context to be readable evidence.
                evidence = f"Exhibit 21 - Subsidiaries: {evidence}"
            made.append(
                Relationship(
                    source=filing.company_name,
                    target=row.name,
                    relation_type="subsidiary",
                    evidence_text=evidence,
                    confidence=1.0,
                    filing_id=filing.filing_id,
                    fiscal_year=filing.fiscal_year,
                    section="exhibit21_subsidiaries",
                )
            )
        return made

    def _store_relationships(
        self, relationships: Iterable[Relationship], filing: Filing
    ) -> tuple[int, int]:
        """Store relationships. Returns (stored, dropped)."""
        filer = self._resolve_name(
            filing.company_name, ticker=filing.ticker, cik=filing.cik
        )
        self.store.upsert_company(filer)

        stored = 0
        dropped = 0
        for relationship in relationships:
            # An unnamed counterparty ("one customer") is not a valid node.
            if is_generic(relationship.target):
                log.debug("dropped unnamed target: %r", relationship.target)
                dropped += 1
                continue

            # "The Company" and other self-references mean the filer,
            # which is always identified by ticker and CIK.
            if is_self_reference(relationship.source) or canonical_key(
                relationship.source
            ) == filer.id:
                source = filer
            else:
                source = self._resolve_name(relationship.source)

            target = self._resolve_name(relationship.target)
            if source is None or target is None or source.id == target.id:
                dropped += 1
                continue

            self.store.upsert_company(source)
            self.store.upsert_company(target)
            self.store.insert_relationship(
                relationship, source_id=source.id, target_id=target.id
            )
            stored += 1
        return stored, dropped

    def process_ticker(
        self, ticker: str, *, years: int = 1, force: bool = False
    ) -> list[FilingResult]:
        filings = self.edgar.list_filings(ticker, forms=("10-K",), limit=years)
        if not filings:
            return [
                FilingResult(
                    ticker=ticker,
                    filing_id="-",
                    fiscal_year=None,
                    error="no 10-K filing found",
                )
            ]
        return [self.process_filing(f, force=force) for f in filings]

    def process_tickers(
        self, tickers: Iterable[str], *, years: int = 1, force: bool = False
    ) -> list[FilingResult]:
        results: list[FilingResult] = []
        for ticker in tickers:
            log.info("--- %s ---", ticker)
            try:
                results.extend(self.process_ticker(ticker, years=years, force=force))
            except Exception as exc:  # noqa: BLE001
                log.exception("processing ticker %s failed", ticker)
                results.append(
                    FilingResult(ticker=ticker, filing_id="-", fiscal_year=None, error=str(exc))
                )
        return results
