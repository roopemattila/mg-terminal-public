"""Store the queue's read filings in the database if the checker accepts them.

The last step of the automatic run (scripts/auto_update.ps1). For each queue
row with status "luettava" (to read) that has data/reviewed/<TICKER>_<year>.json:
  - review_check: any rejected row -> status "tarkistettava" (to review), not stored
  - otherwise a backup (once per run), ingest_reviewed --force,
    status "tallennettu" (stored)
Finally a Parquet export, if anything was stored. (The status values are Finnish
because they are persisted in data/reviewed/work/queue.json.)

    python scripts/auto_ingest.py            # store
    python scripts/auto_ingest.py --dry-run  # show what would be done
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgterminal.review import REVIEWED_DIR, check_rows, work_sections  # noqa: E402

QUEUE = REVIEWED_DIR / "work" / "queue.json"


def run(*args: str) -> int:
    return subprocess.call([sys.executable, *args], cwd=ROOT)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not QUEUE.exists():
        print("no queue")
        return 0
    queue = json.loads(QUEUE.read_text(encoding="utf-8"))
    ready: list[tuple[dict, Path]] = []
    for item in queue:
        if item["status"] != "luettava":
            continue
        path = REVIEWED_DIR / f"{item['ticker']}_{item['fiscal_year']}.json"
        if not path.exists():
            continue  # not read yet, stays in the queue
        spec = json.loads(path.read_text(encoding="utf-8"))
        sections, meta = work_sections(item["ticker"])
        if spec.get("filing_id") != item["filing_id"]:
            item["status"], item["note"] = "tarkistettava", "filing_id does not match the queue"
            continue
        bad = [f for f in check_rows(spec["relationships"], sections, meta["company"]) if not f.ok]
        if bad:
            item["status"] = "tarkistettava"
            item["note"] = "; ".join(f"{f.target}: {f.reason}" for f in bad[:5])
            continue
        ready.append((item, path))

    print(f"to store {len(ready)}: {', '.join(i['ticker'] for i, _ in ready) or '-'}")
    if args.dry_run or not ready:
        if not args.dry_run:
            QUEUE.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
        return 0

    if run("scripts/export_data.py") != 0:
        print("backup failed - not storing")
        return 1
    for item, path in ready:
        status = run("scripts/ingest_reviewed.py", str(path), "--force")
        item["status"] = "tallennettu" if status == 0 else "tarkistettava"
        item["stored"] = datetime.now().isoformat(timespec="seconds")
    QUEUE.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
    run("scripts/export_data.py")
    # Full aggregation: --tickers would replace the file with only the given companies.
    run("scripts/build_concentration.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
