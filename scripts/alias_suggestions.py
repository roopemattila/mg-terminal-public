"""Alias suggestions: targets of read relationships that did not merge with a listed company.

Walks through the targets in data/reviewed/*.json (no subsidiaries), looks up
which database company each name merged with, and if that company has no ticker, suggests
a listed company by name similarity. Changes nothing: the output is
a list the user approves (ALIASES in resolve/names.py).

    python scripts/alias_suggestions.py > docs/qa/<date>-alias-suggestions.md
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402

from mgterminal.config import get_config  # noqa: E402
from mgterminal.resolve.names import ALIASES, canonical_key  # noqa: E402
from mgterminal.store.db import snapshot_database  # noqa: E402

MIN_SCORE = 0.82


def main() -> int:
    path, _ = snapshot_database(get_config().db_path, Path(tempfile.gettempdir()) / "mgterminal-query")
    conn = duckdb.connect(str(path), read_only=True)
    companies = conn.execute("SELECT id, name, ticker FROM companies").fetchall()
    conn.close()
    by_id = {cid: (name, ticker) for cid, name, ticker in companies}
    listed = [(canonical_key(name), name, ticker) for _, name, ticker in companies if ticker]

    counts: Counter[str] = Counter()
    for file in (ROOT / "data" / "reviewed").glob("*.json"):
        for row in json.loads(file.read_text(encoding="utf-8")).get("relationships", []):
            if row["relation_type"] != "subsidiary":
                counts[row["target"]] += 1

    print("# Alias suggestions\n")
    print("Targets of read relationships that merged with a company without a ticker, and the nearest")
    print(f"listed company (similarity >= {MIN_SCORE}). Approved ones are added to the `ALIASES` dictionary.\n")
    print("| Target | Mentions | Suggestion | Ticker | Score |")
    print("|---|---:|---|---|---:|")
    shown = 0
    for target, n in counts.most_common():
        key = canonical_key(target)
        if not key or key in ALIASES:
            continue
        entity = by_id.get(key)
        if entity and entity[1]:
            continue  # already merges with a listed company
        best = max(((SequenceMatcher(None, key, k).ratio(), name, ticker) for k, name, ticker in listed
                    if k and (k.startswith(key.split()[0]) or key.startswith(k.split()[0]))),
                   default=(0.0, "", ""))
        if best[0] >= MIN_SCORE:
            print(f"| {target} | {n} | {best[1]} | {best[2]} | {best[0]:.2f} |")
            shown += 1
    print(f"\n{shown} suggestions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
