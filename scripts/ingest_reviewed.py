"""Store the relationships of a hand-read 10-K in the database without a language model.

The relationships come from a JSON file (data/reviewed/<TICKER>_<year>.json) that
a reader (a human or Claude) has compiled by reading the filing. The rest of the processing is
the same as in an `ingest` run: the filing is fetched from SEC, Exhibit 21 is parsed
by rules, and every relationship passes through the same filters:
the quote is found verbatim in the section, the quote mentions the target, the target is
a named company and not the filer itself.

    python scripts/ingest_reviewed.py data/reviewed/IREN_2026.json
    python scripts/ingest_reviewed.py data/reviewed/IREN_2026.json --force   # replaces the filing's rows
    python scripts/ingest_reviewed.py data/reviewed/*.json --force          # several at once

Also supports 20-F filings (foreign companies), see src/mgterminal/review.py.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgterminal.extract.llm import _drop_unverifiable  # noqa: E402
from mgterminal.extract.schema import ExtractedRelation, ExtractionResult, Relationship  # noqa: E402
from mgterminal.parse.sections import Section  # noqa: E402
from mgterminal.parse.exhibit21 import parse_subsidiaries  # noqa: E402
from mgterminal.parse.sections import parse_exhibit_21  # noqa: E402
from mgterminal.pipeline import Pipeline  # noqa: E402
from mgterminal.review import find_filing, load_sections  # noqa: E402

log = logging.getLogger("ingest_reviewed")


class ReviewedExtractor:
    """Replaces the language model: returns the file's relationships, checked."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.report: list[tuple[str, str, str]] = []

    def extract_sections(self, sections: Iterable[Section], *, company: str, filing_id: str,
                         fiscal_year: int | None, **_: object) -> list[Relationship]:
        by_name = {s.name: s for s in sections}
        out: list[Relationship] = []
        for row in self.rows:
            section = by_name.get(row["section"])
            if section is None:
                self.report.append(("rejected", row["target"], f"no section {row['section']}"))
                continue
            relation = ExtractedRelation(
                source=company,
                target=row["target"],
                relation_type=row["relation_type"],
                share_pct=row.get("share_pct"),
                evidence_text=row["evidence_text"],
                confidence=row.get("confidence", 0.9),
            )
            kept = _drop_unverifiable(ExtractionResult(relationships=[relation]), section.text)
            if not kept.relationships:
                self.report.append(("rejected", row["target"], "quote not found or does not mention the target"))
                continue
            out.append(Relationship.from_extracted(kept.relationships[0], filing_id=filing_id,
                                                   fiscal_year=fiscal_year, section=section.name))
            self.report.append(("ok", row["target"], row["relation_type"]))
        return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--force", action="store_true", help="replace the filing's earlier rows")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    status = 0
    for file in args.files:
        spec = json.loads(file.read_text(encoding="utf-8"))
        extractor = ReviewedExtractor(spec["relationships"])
        pipeline = Pipeline(extractor=extractor)  # type: ignore[arg-type]
        try:
            filing = find_filing(pipeline.edgar, spec["ticker"], spec["filing_id"])
            stored, dropped, replaced, subsidiaries = store_reviewed(pipeline, filing, extractor, force=args.force)
        except Exception as exc:  # noqa: BLE001 - one file does not crash the others
            print(f"{file}: ERROR {exc}")
            status = 1
            continue
        rejected = [r for r in extractor.report if r[0] != "ok"]
        for _, target, note in rejected:
            print(f"  rejected {target}: {note}")
        print(f"{spec['ticker']} {filing.form} FY{filing.fiscal_year}: read {len(extractor.rows)}, "
              f"stored {stored} (+{subsidiaries} Exhibit 21), rejected {dropped + len(rejected)}, "
              f"replaced {replaced}")
    return status


def store_reviewed(pipeline: Pipeline, filing, extractor: ReviewedExtractor, *, force: bool):
    """Like Pipeline.process_filing, but sections from review.load_sections (also 20-F)."""
    store = pipeline.store
    if not force and store.is_filing_processed(filing.filing_id):
        raise RuntimeError(f"filing {filing.filing_id} is already in the database (use --force to replace)")
    sections, exhibit = load_sections(pipeline.edgar, filing)
    relationships = extractor.extract_sections(sections, company=filing.company_name,
                                               filing_id=filing.filing_id, fiscal_year=filing.fiscal_year)
    subsidiaries = []
    if exhibit:
        rows = parse_subsidiaries(parse_exhibit_21(exhibit).text, parent_name=filing.company_name)
        subsidiaries = pipeline._subsidiary_relationships(rows, filing) if rows else []
    replaced = store.delete_filing_relationships(filing.filing_id) if force else 0
    stored, dropped = pipeline._store_relationships(relationships, filing)
    # Exhibit 21 rows separately, so read relationships and subsidiaries are reported as separate counts.
    stored_subs, _ = pipeline._store_relationships(subsidiaries, filing)
    store.record_filing(filing_id=filing.filing_id, cik=filing.cik, ticker=filing.ticker, form=filing.form,
                        filing_date=filing.filing_date, report_date=filing.report_date,
                        fiscal_year=filing.fiscal_year, url=filing.primary_url)
    return stored, dropped, replaced, stored_subs


if __name__ == "__main__":
    raise SystemExit(main())
