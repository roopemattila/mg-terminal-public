"""Run the whole S&P 500 unattended.

Two things make this more than a long `ingest` command:

1. **In batches.** Each batch opens and closes the database, so the view can
   take a fresh snapshot between batches. In a single run the database would be
   locked for a day and the view would not refresh at all.

2. **Resumes after interruption.** The `filings` table records what is already done, so
   the run can be killed and restarted without losing work.

Usage:
    python scripts/run_sp500.py [--batch 8] [--limit N] [--csv data/sp500.csv]
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgterminal.config import get_config  # noqa: E402
from mgterminal.pipeline import Pipeline  # noqa: E402
from mgterminal.store.db import Store, snapshot_database  # noqa: E402

# The same directory the view reads from.
import tempfile  # noqa: E402
UI_SNAPSHOT_DIR = Path(tempfile.gettempdir()) / "mgterminal-ui"

log = logging.getLogger("sp500")


def load_tickers(csv_path: Path) -> list[str]:
    """Read tickers. SEC uses a dash where the index list uses a dot."""
    with csv_path.open(encoding="utf-8") as handle:
        return [row["Symbol"].strip().replace(".", "-") for row in csv.DictReader(handle)]


def wait_for_database(timeout_minutes: int = 180) -> None:
    """Wait until another run, if any, releases the write lock.

    DuckDB allows only one writer. This way the script can be started
    before the previous run has finished - it waits for its turn.
    """
    deadline = time.time() + timeout_minutes * 60
    announced = False
    while True:
        try:
            Store().close()
            if announced:
                log.info("database released, continuing")
            return
        except Exception as exc:
            if time.time() > deadline:
                raise RuntimeError(f"database stayed locked for {timeout_minutes} min") from exc
            if not announced:
                log.info("database is locked by another run, waiting...")
                announced = True
            time.sleep(30)


def already_done(tickers: list[str]) -> set[str]:
    """Tickers that already have a filing in the database."""
    with Store() as store:
        rows = store._rows("SELECT DISTINCT ticker FROM filings WHERE ticker IS NOT NULL")
    return {r["ticker"] for r in rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", default=str(ROOT / "data" / "sp500.csv"))
    parser.add_argument("--batch", type=int, default=8, help="companies per batch")
    parser.add_argument("--limit", type=int, default=0, help="run only the first N")
    parser.add_argument("--years", type=int, default=1)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("mgterminal.extract.llm").setLevel(logging.WARNING)

    wait_for_database()

    config = get_config()
    tickers = load_tickers(Path(args.csv))
    if args.limit:
        tickers = tickers[: args.limit]

    done = already_done(tickers)
    todo = [t for t in tickers if t not in done]

    log.info("=" * 68)
    log.info("S&P 500: %s companies, %s already done, %s remaining", len(tickers), len(done), len(todo))
    log.info("backend=%s model=%s chunk=%s characters",
             config.backend, config.ollama_model, config.chunk_chars or "default")
    log.info("=" * 68)

    started = time.time()
    processed = failed = 0

    for index in range(0, len(todo), args.batch):
        batch = todo[index : index + args.batch]
        batch_no = index // args.batch + 1
        total_batches = (len(todo) + args.batch - 1) // args.batch

        # A new Pipeline for each batch: the database is released in between, so the view
        # can take a fresh snapshot.
        wait_for_database(timeout_minutes=30)
        try:
            with Pipeline(config=config) as pipeline:
                for position, ticker in enumerate(batch, 1):
                    # Log per company right away: writing at the end of a batch
                    # would mean half an hour of silence at a time.
                    log.info(
                        "[%d/%d] %s starting...", processed + 1, len(todo), ticker
                    )
                    began = time.time()
                    for result in pipeline.process_ticker(ticker, years=args.years):
                        processed += 1
                        took = time.time() - began
                        if result.error:
                            failed += 1
                            log.warning("%-6s ERROR  %s", result.ticker, result.error[:90])
                        elif result.skipped:
                            log.info("%-6s skipped (already in database)", result.ticker)
                        else:
                            log.info(
                                "%-6s %s  %4.1f min  sections=%d extracted=%3d "
                                "stored=%3d dropped=%d",
                                result.ticker, result.fiscal_year, took / 60,
                                result.sections, result.extracted,
                                result.stored, result.dropped,
                            )
                stats = pipeline.store.stats()
        except Exception:
            log.exception("batch %s crashed entirely, continuing with the next", batch_no)
            failed += len(batch)
            continue

        # The database was just released at the end of the batch. The view has no time to take
        # a copy in this fraction of a second, so it is taken here.
        try:
            _, fresh = snapshot_database(config.db_path, UI_SNAPSHOT_DIR)
            if fresh:
                log.info("view snapshot refreshed")
        except Exception as exc:  # noqa: BLE001 - the copy is not critical
            log.warning("snapshot failed: %s", exc)

        elapsed = time.time() - started
        rate = elapsed / max(processed, 1)
        remaining = (len(todo) - processed) * rate
        log.info(
            "--- batch %d/%d done | %d/%d companies | %.1f min/company | estimated remaining %.1f h "
            "| database: %s companies, %s relationships ---",
            batch_no, total_batches, processed, len(todo), rate / 60, remaining / 3600,
            stats["companies"], stats["relationships"],
        )

    log.info("=" * 68)
    log.info(
        "DONE: %s processed, %s errors, took %.1f h",
        processed, failed, (time.time() - started) / 3600,
    )
    with Store() as store:
        log.info("database: %s", store.stats())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
