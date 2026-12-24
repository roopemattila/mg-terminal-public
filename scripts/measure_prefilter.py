"""Measure the effect of the risk factor pre-filter without a language model.

Walks through the cached 10-K filings (data/cache/), parses
the risk factor section and computes:

  1. the share of characters removed from the risk factor section (median, distribution)
  2. an estimate of recall loss: of the relationships extracted from the risk factor section in the database,
     those whose evidence falls in removed paragraphs. These
     relationships the filter would have lost.

Does not write to the database or make network requests. The database is read from the snapshot.

    python scripts/measure_prefilter.py
    python scripts/measure_prefilter.py --limit 120 --examples 20
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import statistics
import sys
import tempfile
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402

from mgterminal.config import get_config  # noqa: E402
from mgterminal.extract.prefilter import prefilter_text  # noqa: E402
from mgterminal.parse.sections import split_10k  # noqa: E402
from mgterminal.store.db import snapshot_database  # noqa: E402

SNAPSHOT_DIR = Path(tempfile.gettempdir()) / "mgterminal-query"
RISK = "item1a_risk_factors"


def cache_path(cache_dir: Path, url: str) -> Path:
    """The same naming rule as EdgarClient._cache_path()."""
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
    tail = url.rsplit("/", 1)[-1] or "doc"
    name = re.sub(r"[^A-Za-z0-9._-]", "_", tail)[:60]
    return cache_dir / f"{digest}_{name}"


def sec_name(cache_dir: Path, cik: int | None) -> str | None:
    """The official SEC name from the cached submissions JSON.

    The same name the pipeline gives the filter (Filing.company_name).
    """
    if cik is None:
        return None
    for path in cache_dir.glob(f"*_CIK{int(cik):010d}.json"):
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("name")
        except (OSError, ValueError):
            continue
    return None


def _normalize(text: str) -> str:
    # The same as extraction's verbatim check (extract/llm.py).
    return " ".join(text.lower().split())


def looks_named(target: str) -> bool:
    """Rough estimate: is the target a named company or a group ("banks", "OTC markets").

    A named target has a capital letter and does not start with a generic word.
    """
    first = target.strip().split(" ")[0] if target.strip() else ""
    if not first or not first[0].isupper():
        return first[:1].isdigit() or first in {"trivago", "poppi", "1touch"}
    lowered = target.lower()
    generic_starts = ("the ", "other ", "large ", "certain ", "u.s. ", "non-u.s. ",
                      "federal ", "state ", "two ", "three ", "several ")
    return not lowered.startswith(generic_starts)


def _work(job: tuple[str, str, str, str, str, int]) -> dict:
    filing_id, ticker, company, url, cache_dir, window = job
    path = cache_path(Path(cache_dir), url)
    out = {"filing_id": filing_id, "ticker": ticker, "status": "ok"}
    if not path.exists():
        out["status"] = "not cached"
        return out
    sections = split_10k(path.read_text(encoding="utf-8", errors="replace"))
    risk = next((s for s in sections if s.name == RISK), None)
    if risk is None:
        out["status"] = "no risk factor section"
        return out
    kept, stats = prefilter_text(risk.text, company=company, window=window)
    out.update(
        original=risk.text,
        kept=kept,
        original_chars=stats.original_chars,
        kept_chars=stats.kept_chars,
        paragraphs=stats.paragraphs,
        kept_paragraphs=stats.kept_paragraphs,
    )
    return out


def _histogram(values: list[float]) -> list[str]:
    bins = Counter(min(int(v * 10), 9) for v in values)
    lines = []
    for b in range(10):
        n = bins.get(b, 0)
        lines.append(f"  {b * 10:3d}-{b * 10 + 10:3d} %  {n:4d}  {'#' * (n // 4)}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=0, help="random sample (0 = all)")
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--examples", type=int, default=10, help="lost examples")
    parser.add_argument("--window", type=int, default=0,
                        help="neighbouring paragraphs around a hit (prefilter_text window)")
    args = parser.parse_args()

    config = get_config()
    db_path, _ = snapshot_database(config.db_path, SNAPSHOT_DIR)
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        filings = conn.execute(
            """
            SELECT f.filing_id, f.ticker, f.cik, f.url
            FROM filings f
            WHERE f.url IS NOT NULL
            ORDER BY f.filing_id
            """
        ).fetchall()
        relations = conn.execute(
            """
            SELECT r.filing_id, r.type, s.name, t.name, r.evidence
            FROM relationships r
            JOIN companies s ON s.id = r.source_id
            JOIN companies t ON t.id = r.target_id
            WHERE split_part(r.section, '#', 1) = ?
            """,
            [RISK],
        ).fetchall()
    finally:
        conn.close()

    # The filter gets the filer's name as in the pipeline (the SEC name).
    filings = [
        (fid, ticker, sec_name(config.cache_dir, cik) or ticker, url)
        for fid, ticker, cik, url in filings
    ]
    if args.limit:
        random.Random(args.seed).shuffle(filings)
        filings = filings[: args.limit]

    jobs = [(f[0], f[1], f[2], f[3], str(config.cache_dir), args.window) for f in filings]
    with Pool(args.workers) as pool:
        results = pool.map(_work, jobs, chunksize=2)

    status = Counter(r["status"] for r in results)
    measured = [r for r in results if r["status"] == "ok"]
    shares = [1 - r["kept_chars"] / r["original_chars"] for r in measured if r["original_chars"]]
    total_orig = sum(r["original_chars"] for r in measured)
    total_kept = sum(r["kept_chars"] for r in measured)
    par_orig = sum(r["paragraphs"] for r in measured)
    par_kept = sum(r["kept_paragraphs"] for r in measured)

    print(f"filings: {len(results)}  {dict(status)}")
    print(f"risk factor section: {total_orig:,} characters -> {total_kept:,} "
          f"({100 * (1 - total_kept / total_orig):.1f}% of characters removed)")
    print(f"paragraphs {par_orig:,} -> {par_kept:,} "
          f"({100 * (1 - par_kept / par_orig):.1f}% removed)")
    q = statistics.quantiles(shares, n=10)
    print(f"removed share per filing: median {100 * statistics.median(shares):.1f}%, "
          f"p10 {100 * q[0]:.1f} %, p25 {100 * statistics.quantiles(shares, n=4)[0]:.1f} %, "
          f"p75 {100 * statistics.quantiles(shares, n=4)[2]:.1f} %, p90 {100 * q[-1]:.1f} %, "
          f"min {100 * min(shares):.1f} %, max {100 * max(shares):.1f} %")
    print("distribution (removed share):")
    print("\n".join(_histogram(shares)))

    # --- recall loss
    by_filing = {r["filing_id"]: r for r in measured}
    checked = not_found = lost = 0
    lost_by_type: Counter = Counter()
    named_all = named_lost = 0
    all_by_type: Counter = Counter()
    lost_rows: list[tuple] = []
    normalized_cache: dict[str, tuple[str, str]] = {}
    for filing_id, rtype, source, target, evidence in relations:
        r = by_filing.get(filing_id)
        if r is None:
            continue
        if filing_id not in normalized_cache:
            normalized_cache[filing_id] = (_normalize(r["original"]), _normalize(r["kept"]))
        original, kept = normalized_cache[filing_id]
        needle = _normalize(evidence)
        if needle not in original:
            # The filing version or sectioning differs from the run; cannot be assessed.
            not_found += 1
            continue
        checked += 1
        all_by_type[rtype] += 1
        named = looks_named(target)
        named_all += named
        if needle not in kept:
            named_lost += named
            lost += 1
            lost_by_type[rtype] += 1
            lost_rows.append((r["ticker"], rtype, source, target, evidence))

    print()
    print(f"risk factor relationships in the database (measured filings): {checked + not_found}")
    print(f"  evidence found in the original section: {checked} (not found: {not_found})")
    if checked:
        print(f"  LOST: {lost} / {checked} = {100 * lost / checked:.1f}%")
        print(f"  of which a named target (rough estimate): {named_lost} / {named_all} = "
              f"{100 * named_lost / max(1, named_all):.1f} %")
    for rtype, n in all_by_type.most_common():
        print(f"    {rtype:12s} {lost_by_type[rtype]:4d} / {n:4d}")
    print()
    print("lost examples (named targets first):")
    lost_rows.sort(key=lambda row: not looks_named(row[3]))
    for ticker, rtype, source, target, evidence in lost_rows[: args.examples]:
        print(f"  [{ticker}] {source} -{rtype}-> {target}")
        print(f"      \"{evidence[:300]}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
