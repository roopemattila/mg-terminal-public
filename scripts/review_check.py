"""Check a read filing's relationships before storing (the database is not touched).

    python scripts/review_check.py data/reviewed/NVDA_2026.json

The same conditions as in extraction: the type is valid, the quote is found verbatim
in the section, the quote mentions the target, the target is a named company and not the reporter.
Exit code 1 if any row is invalid.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mgterminal.review import check_rows, work_sections  # noqa: E402


def main() -> int:
    status = 0
    for name in sys.argv[1:]:
        spec = json.loads(Path(name).read_text(encoding="utf-8"))
        sections, meta = work_sections(spec.get("work") or spec["ticker"])
        if spec.get("filing_id") != meta["filing_id"]:
            print(f"{name}: filing_id {spec.get('filing_id')} != prepared {meta['filing_id']}")
            status = 1
        findings = check_rows(spec["relationships"], sections, meta["company"])
        bad = [f for f in findings if not f.ok]
        for f in bad:
            print(f"  REJECTED {f.relation_type:11s} {f.target}: {f.reason}")
        print(f"{name}: {len(findings) - len(bad)} valid, {len(bad)} rejected")
        status |= 1 if bad else 0
    return status


if __name__ == "__main__":
    raise SystemExit(main())
