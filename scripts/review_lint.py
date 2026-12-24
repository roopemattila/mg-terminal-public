"""Flag typical reading errors in read relationships (docs/app/reading_filings.md).

The checker (review_check.py) verifies the quote; this finds rows that are
probably mistyped or weak. Does not change files.

    python scripts/review_lint.py data/reviewed/*.json
    python scripts/review_lint.py data/reviewed/*.json --fix   # removes only certain errors

Certain errors (--fix removes them): a "not material" quote and a compensation peer group. Other flags need a human or Claude to look.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent)", re.I)

# (name, condition(row, evidence_lower) -> bool, certain error?)
RULES = [
    ("not material", lambda r, e: bool(re.search(r"\bnot material\b|\bimmaterial\b", e)), True),
    ("peer group", lambda r, e: "peer group" in e or "compensation peer" in e, True),
    ("license as customer", lambda r, e: r["relation_type"] == "customer"
        and bool(re.search(r"\blicens|\broyalt|\boption (?:fee|exercise)", e)), False),
    ("pending deal", lambda r, e: r["relation_type"] in ("subsidiary", "investment")
        and bool(re.search(r"\bpending\b|\bagreement to acquire\b|\bexpected to close\b|\bdefinitive agreement\b", e)), False),
    ("business unit", lambda r, e: r["relation_type"] == "subsidiary"
        and bool(re.search(r"\bbusiness\b", r["target"], re.I)), False),
    ("yli 50 % investment", lambda r, e: r["relation_type"] == "investment"
        and any(50 < float(p) <= 100 for p in PCT.findall(e)), False),
    ("small owner", lambda r, e: r["relation_type"] == "owner"
        and bool(PCT.findall(e)) and max(float(p) for p in PCT.findall(e)) < 5, False),
    ("sold", lambda r, e: r["relation_type"] in ("subsidiary", "investment")
        and bool(re.search(r"\b(?:sold|divested|disposed of|spin-?off|spun off)\b", e)), False),
]


def lint(path: Path) -> tuple[list[tuple[str, dict, bool]], dict]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    hits = []
    for row in spec["relationships"]:
        evidence = row.get("evidence_text", "").lower()
        for name, rule, certain in RULES:
            if rule(row, evidence):
                hits.append((name, row, certain))
    return hits, spec


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--fix", action="store_true", help="remove certain errors from the files")
    args = parser.parse_args()
    total = 0
    for path in args.files:
        hits, spec = lint(path)
        if not hits:
            continue
        for name, row, certain in hits:
            total += 1
            mark = "REMOVE" if certain else "check "
            print(f"{mark} {spec['ticker']:<6} {name:<20} {row['relation_type']:<10} {row['target'][:40]:<40} "
                  f"| {row['evidence_text'][:80]}")
        if args.fix:
            drop = {id(row) for _, row, certain in hits if certain}
            if drop:
                spec["relationships"] = [r for r in spec["relationships"] if id(r) not in drop]
                path.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{total} flags", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
