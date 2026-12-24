"""Pipeline tests with fakes: no network and no language model."""

from __future__ import annotations

import pytest

from mgterminal.config import Config
from mgterminal.extract.backends import BackendError
from mgterminal.extract.llm import RelationExtractor
from mgterminal.extract.schema import ExtractedRelation, ExtractionResult, Relationship
from mgterminal.fetch.edgar import Filing
from mgterminal.parse.sections import Section
from mgterminal.pipeline import Pipeline
from mgterminal.store.db import Store

FOXCONN_EVIDENCE = (
    "Foxconn assembles a substantial majority of the Company's iPhone products in Asia."
)
TSMC_EVIDENCE = (
    "Taiwan Semiconductor Manufacturing Company manufactures substantially all of the "
    "Company's custom silicon."
)

FILING = Filing(
    cik=320193,
    company_name="Apple Inc.",
    ticker="AAPL",
    form="10-K",
    accession="0000320193-25-000079",
    filing_date="2025-10-31",
    report_date="2025-09-27",
    primary_document="aapl-20250927.htm",
    fiscal_year=2025,
)


class FakeEdgar:
    """Returns fixed responses instead of EDGAR."""

    def __init__(self) -> None:
        self.closed = False

    def ticker_map(self):
        return {
            "AAPL": {"ticker": "AAPL", "cik": 320193, "title": "Apple Inc."},
            "TSM": {
                "ticker": "TSM",
                "cik": 1046179,
                "title": "TAIWAN SEMICONDUCTOR MANUFACTURING CO LTD",
            },
        }

    def fetch_document(self, filing):
        return (
            "<html><body><p>Item 1. Business</p><p>"
            + FOXCONN_EVIDENCE
            + " " * 600
            + "</p><p>Item 2. Properties</p></body></html>"
        )

    def fetch_exhibit_21(self, filing):
        return None

    def list_filings(self, ticker, **kwargs):
        return [FILING]

    def close(self):
        self.closed = True


class FakeExtractor:
    """Returns fixed relationships instead of the language model."""

    def __init__(self, relationships=None) -> None:
        self.calls: list[list[Section]] = []
        self._relationships = relationships

    def extract_sections(self, sections, **kwargs):
        sections = list(sections)
        self.calls.append(sections)
        if self._relationships is not None:
            return self._relationships
        return [
            Relationship(
                source="Apple Inc.",
                target="Foxconn",
                relation_type="supplier",
                evidence_text=FOXCONN_EVIDENCE,
                confidence=0.9,
                filing_id=kwargs["filing_id"],
                fiscal_year=kwargs["fiscal_year"],
                section="item1_business",
            ),
            Relationship(
                source="Apple Inc.",
                target="Taiwan Semiconductor Manufacturing Company",
                relation_type="supplier",
                evidence_text=TSMC_EVIDENCE,
                confidence=0.8,
                filing_id=kwargs["filing_id"],
                fiscal_year=kwargs["fiscal_year"],
                section="item1_business",
            ),
        ]


@pytest.fixture()
def pipeline(tmp_path):
    config = Config(
        sec_user_agent="Test User test@example.com",
        anthropic_api_key="test",
        anthropic_model="claude-opus-5",
        db_path=tmp_path / "test.duckdb",
        cache_dir=tmp_path / "cache",
        sec_rate_limit=8.0,
    )
    pipe = Pipeline(
        config=config,
        edgar=FakeEdgar(),
        extractor=FakeExtractor(),
        store=Store(tmp_path / "test.duckdb", config=config),
    )
    yield pipe
    pipe.close()


def test_process_filing_stores_companies_and_relationships(pipeline: Pipeline) -> None:
    result = pipeline.process_filing(FILING)

    assert result.error is None
    assert result.extracted == 2
    assert result.stored == 2
    stats = pipeline.store.stats()
    assert stats["relationships"] == 2
    assert stats["filings"] == 1
    # Apple + Foxconn + TSMC
    assert stats["companies"] == 3


def test_filer_gets_cik_and_ticker(pipeline: Pipeline) -> None:
    pipeline.process_filing(FILING)
    apple = pipeline.store.find_company("AAPL")
    assert apple["cik"] == 320193
    assert apple["name"] == "Apple Inc."


def test_target_is_matched_to_sec_ticker_list(pipeline: Pipeline) -> None:
    """A name extracted from text gets its CIK from the SEC list."""
    pipeline.process_filing(FILING)
    tsmc = pipeline.store.find_company("TSM")
    assert tsmc is not None
    assert tsmc["cik"] == 1046179


def test_second_run_is_skipped(pipeline: Pipeline) -> None:
    pipeline.process_filing(FILING)
    again = pipeline.process_filing(FILING)
    assert again.skipped is True
    assert again.stored == 0


def test_force_reprocesses_without_duplicating(pipeline: Pipeline) -> None:
    pipeline.process_filing(FILING)
    again = pipeline.process_filing(FILING, force=True)
    assert again.skipped is False
    # The same evidence from the same filing does not create a new row.
    assert pipeline.store.stats()["relationships"] == 2


def test_self_loop_is_dropped(tmp_path) -> None:
    config = Config(
        sec_user_agent="Test User test@example.com",
        anthropic_api_key="test",
        anthropic_model="claude-opus-5",
        db_path=tmp_path / "loop.duckdb",
        cache_dir=tmp_path / "cache",
        sec_rate_limit=8.0,
    )
    self_link = Relationship(
        source="Apple Inc.",
        target="Apple, Inc.",
        relation_type="subsidiary",
        evidence_text="Apple Inc. is the parent company of Apple Inc. in this bad row.",
        confidence=0.9,
        filing_id=FILING.filing_id,
        fiscal_year=2025,
    )
    with Pipeline(
        config=config,
        edgar=FakeEdgar(),
        extractor=FakeExtractor([self_link]),
        store=Store(tmp_path / "loop.duckdb", config=config),
    ) as pipe:
        result = pipe.process_filing(FILING)
        assert result.extracted == 1
        assert result.stored == 0


def test_fetch_error_is_reported_not_raised(pipeline: Pipeline) -> None:
    def boom(_filing):
        raise RuntimeError("EDGAR not responding")

    pipeline.edgar.fetch_document = boom  # type: ignore[method-assign]
    result = pipeline.process_filing(FILING)
    assert result.error == "EDGAR not responding"
    assert pipeline.store.stats()["filings"] == 0


class FakeBackend:
    """A backend that returns fixed results without a network."""

    name = "fake"
    max_chunk_chars = 60_000

    def __init__(self, result=None, error=None) -> None:
        self.result = result if result is not None else ExtractionResult()
        self.error = error
        self.calls = 0

    def complete(self, system: str, prompt: str) -> ExtractionResult:
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


def _extractor(backend) -> RelationExtractor:
    config = Config(
        sec_user_agent="Test User test@example.com",
        anthropic_api_key="test",
        anthropic_model="claude-opus-5",
        db_path=":memory:",
        cache_dir="cache",
        sec_rate_limit=8.0,
    )
    return RelationExtractor(config, backend=backend)


def _extract(extractor, text: str):
    return extractor.extract_section(
        Section(name="item1_business", text=text),
        company="Apple Inc.",
        ticker="AAPL",
        cik=320193,
        filing_id=FILING.filing_id,
        fiscal_year=2025,
        retries=0,
    )


def test_empty_result_is_handled() -> None:
    assert _extract(_extractor(FakeBackend()), "x" * 1000) == []


def test_backend_error_does_not_raise() -> None:
    backend = FakeBackend(error=BackendError("model not responding"))
    assert _extract(_extractor(backend), "x" * 1000) == []


def test_extractor_attaches_filing_metadata() -> None:
    parsed = ExtractionResult(
        relationships=[
            ExtractedRelation(
                source="Apple Inc.",
                target="Foxconn",
                relation_type="supplier",
                evidence_text=FOXCONN_EVIDENCE,
                confidence=0.9,
            )
        ]
    )
    results = _extract(_extractor(FakeBackend(parsed)), f"Preamble. {FOXCONN_EVIDENCE} Rest.")
    assert len(results) == 1
    assert results[0].filing_id == FILING.filing_id
    assert results[0].fiscal_year == 2025
    assert results[0].section == "item1_business"


def test_invented_quote_is_dropped_by_extractor() -> None:
    parsed = ExtractionResult(
        relationships=[
            ExtractedRelation(
                source="Apple Inc.",
                target="Intel",
                relation_type="supplier",
                evidence_text="Apple has agreed to acquire Intel's foundry business in full.",
                confidence=0.9,
            )
        ]
    )
    assert _extract(_extractor(FakeBackend(parsed)), f"Preamble. {FOXCONN_EVIDENCE}") == []


def test_force_replaces_the_filings_rows(pipeline: Pipeline) -> None:
    """Without replacing, new rows would sit next to the old ones.

    A real case: Microsoft's OpenAI relationship was stored with the type
    `owner` (= OpenAI owns Microsoft), which was backwards. When
    `investment` was added to the schema, the rerun had to replace the old
    rows - not produce two different types for the same relationship.
    """
    pipeline.process_filing(FILING)
    assert pipeline.store.stats()["relationships"] == 2

    pipeline.extractor = FakeExtractor(
        [
            Relationship(
                source="Apple Inc.",
                target="Foxconn",
                relation_type="investment",
                evidence_text=FOXCONN_EVIDENCE,
                confidence=0.9,
                filing_id=FILING.filing_id,
                fiscal_year=2025,
                section="item1_business",
            )
        ]
    )
    result = pipeline.process_filing(FILING, force=True)

    assert result.replaced == 2
    assert pipeline.store.stats()["relationships"] == 1
    assert {r["type"] for r in pipeline.store.relationships()} == {"investment"}


def test_normal_run_does_not_replace_anything(pipeline: Pipeline) -> None:
    pipeline.process_filing(FILING)
    again = pipeline.process_filing(FILING)
    assert again.skipped is True
    assert again.replaced == 0


def test_exhibit21_bypasses_the_language_model(tmp_path) -> None:
    """A table-form exhibit is parsed, not fed to the model.

    Comcast's 1487 subsidiaries took over half an hour with the language model and
    stopped at the token limit. Parsing is complete and takes milliseconds.
    """
    config = Config(
        sec_user_agent="Test User test@example.com",
        anthropic_api_key="test",
        anthropic_model="claude-opus-5",
        db_path=tmp_path / "ex21.duckdb",
        cache_dir=tmp_path / "cache",
        sec_rate_limit=8.0,
    )

    class EdgarWithExhibit(FakeEdgar):
        def fetch_exhibit_21(self, filing):
            return (
                "<html><body><p>Exhibit 21.1</p>"
                "<table><tr><td>Apple Japan, Inc.</td><td>Japan</td></tr>"
                "<tr><td>Apple Canada Inc.</td><td>Canada</td></tr></table>"
                "</body></html>"
            )

    extractor = FakeExtractor([])
    with Pipeline(
        config=config,
        edgar=EdgarWithExhibit(),
        extractor=extractor,
        store=Store(tmp_path / "ex21.duckdb", config=config),
    ) as pipe:
        result = pipe.process_filing(FILING)

        # The model got only the 10-K sections, not the exhibit.
        sent = [s.name for batch in extractor.calls for s in batch]
        assert "exhibit21_subsidiaries" not in sent

        assert result.stored == 2
        rows = pipe.store.relationships()
        assert {r["type"] for r in rows} == {"subsidiary"}
        assert {r["target_name"] for r in rows} == {"Apple Japan, Inc.", "Apple Canada Inc."}
        # Rule-based parsing does not guess.
        assert all(r["confidence"] == 1.0 for r in rows)
        assert all(r["section"] == "exhibit21_subsidiaries" for r in rows)


def test_non_table_exhibit_still_goes_to_the_model(tmp_path) -> None:
    config = Config(
        sec_user_agent="Test User test@example.com",
        anthropic_api_key="test",
        anthropic_model="claude-opus-5",
        db_path=tmp_path / "prose.duckdb",
        cache_dir=tmp_path / "cache",
        sec_rate_limit=8.0,
    )

    class EdgarWithProse(FakeEdgar):
        def fetch_exhibit_21(self, filing):
            return "<html><body><p>The registrant has no significant subsidiaries.</p></body></html>"

    extractor = FakeExtractor([])
    with Pipeline(
        config=config,
        edgar=EdgarWithProse(),
        extractor=extractor,
        store=Store(tmp_path / "prose.duckdb", config=config),
    ) as pipe:
        pipe.process_filing(FILING)
        sent = [s.name for batch in extractor.calls for s in batch]
        assert "exhibit21_subsidiaries" in sent
