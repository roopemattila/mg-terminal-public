"""Command line: python -m mgterminal <command>."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .analyze.graph import (
    build_graph,
    centrality,
    customer_concentration,
    neighbors,
    shortest_path,
)
from .config import ConfigError, get_config
from .store.db import Store

TEST_SET = ["AAPL", "NVDA", "MSFT", "TSLA", "INTC"]


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _company_id(store: Store, needle: str) -> str:
    row = store.find_company(needle)
    if row is None:
        raise SystemExit(f"Company not found in database: {needle}")
    return row["id"]


def cmd_ingest(args: argparse.Namespace) -> int:
    from .pipeline import Pipeline  # imported only when needed (requires an API key)

    tickers = args.tickers or TEST_SET
    with Pipeline() as pipeline:
        results = pipeline.process_tickers(tickers, years=args.years, force=args.force)
        stats = pipeline.store.stats()

    for result in results:
        status = "SKIPPED" if result.skipped else ("ERROR" if result.error else "OK")
        print(
            f"{result.ticker:<6} {result.fiscal_year or '----'} {status:<9}"
            f" sections={result.sections} extracted={result.extracted}"
            f" stored={result.stored} dropped={result.dropped}"
            + (f" replaced={result.replaced}" if result.replaced else "")
            + (f" :: {result.error}" if result.error else "")
        )
    print(f"\nDatabase: {stats}")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    with Store() as store:
        print(json.dumps(store.stats(), indent=2))
    return 0


def cmd_companies(args: argparse.Namespace) -> int:
    with Store() as store:
        for row in store.companies():
            print(f"{(row['ticker'] or '-'):<6} {row['name']}  [{row['id']}]")
    return 0


def cmd_dedupe(args: argparse.Namespace) -> int:
    """Merge entities that the current alias table reduces to the same key."""
    from .resolve.names import canonical_key

    with Store() as store:
        before = store.stats()
        merges = store.dedupe_companies(canonical_key)
        after = store.stats()

    if not merges:
        print("Nothing to merge.")
        return 0
    for old, new, moved in merges:
        print(f"{old:<34} -> {new:<34} ({moved} relationships)")
    print(
        f"\nCompanies {before['companies']} -> {after['companies']}, "
        f"relationships {before['relationships']} -> {after['relationships']}"
    )
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    """Clean up unnamed targets and orphan companies."""
    from .resolve.names import is_generic

    with Store() as store:
        before = store.stats()
        removed = store.prune_generic(is_generic)
        orphans = store.prune_orphan_companies()
        after = store.stats()

    for name, count in removed:
        print(f"removed {name!r} ({count} relationships)")
    if orphans:
        print(f"removed {orphans} orphan companies")
    if not removed and not orphans:
        print("Nothing to clean up.")
        return 0
    print(
        f"\nCompanies {before['companies']} -> {after['companies']}, "
        f"relationships {before['relationships']} -> {after['relationships']}"
    )
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    with Store() as store:
        company_id = _company_id(store, args.company)
        rows = store.relationships(company_id=company_id, min_confidence=args.min_confidence)
        graph = build_graph(rows)

        print(f"# {company_id}: {len(rows)} relationships\n")
        for item in neighbors(graph, company_id):
            arrow = "->" if item["direction"] == "out" else "<-"
            share = f" ({item['share_pct']}%)" if item.get("share_pct") else ""
            print(f"{item['type']:<11} {arrow} {item['other_name']}{share}")
            if args.evidence:
                print(f"    {item['evidence'][:300]}")
                print(f"    source: {item['filing_id']}\n")

        concentration = customer_concentration(graph, company_id)
        if concentration["customer_count"]:
            print(
                f"\nCustomer concentration: {concentration['customer_count']} customers, "
                f"disclosed share {concentration['disclosed_share_pct']}%, "
                f"HHI {concentration['hhi']}"
            )
    return 0


def cmd_path(args: argparse.Namespace) -> int:
    with Store() as store:
        source = _company_id(store, args.source)
        target = _company_id(store, args.target)
        graph = build_graph(store.relationships(min_confidence=args.min_confidence))
        steps = shortest_path(graph, source, target)

    if not steps:
        print("No path found.")
        return 1
    for step in steps:
        print(f"{step['from_name']} --[{step['type']}]--> {step['to_name']}")
        if args.evidence:
            print(f"    {(step['evidence'] or '')[:300]}\n")
    return 0


def cmd_central(args: argparse.Namespace) -> int:
    with Store() as store:
        graph = build_graph(store.relationships(min_confidence=args.min_confidence))
    print(f"{'name':<40} {'degree':>8} {'between':>9} {'eigen':>8}")
    for row in centrality(graph, top=args.top):
        print(
            f"{row['name'][:38]:<40} {row['degree']:>8.4f}"
            f" {row['betweenness']:>9.4f} {row['eigenvector']:>8.4f}"
        )
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    """Launch the desktop app (Electron) from the project's latest build."""
    import os
    import shutil
    import subprocess

    from mgterminal.config import PROJECT_ROOT

    app_dir = PROJECT_ROOT / "app"
    npm = shutil.which("npm")
    if npm is None or not (app_dir / "node_modules").exists():
        print("Install first: cd app && npm install  (or use an installed MG Terminal)")
        return 1
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    return subprocess.call([npm, "start"], cwd=app_dir, env=env)


def cmd_api(args: argparse.Namespace) -> int:
    """FastAPI backend for the desktop app. Listens on 127.0.0.1 only."""
    import os

    import uvicorn

    from .api.app import create_app

    token = args.token if args.token is not None else (os.getenv("MGT_API_TOKEN") or None)
    uvicorn.run(create_app(token=token or "", warm=True), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mgterminal",
        description="Network of company relationships from SEC EDGAR filings",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest = sub.add_parser("ingest", help="fetch 10-K filings and extract relationships")
    ingest.add_argument("tickers", nargs="*", help=f"default: {' '.join(TEST_SET)}")
    ingest.add_argument("--years", type=int, default=1, help="annual reports per company")
    ingest.add_argument("--force", action="store_true", help="reprocess filings already done")
    ingest.set_defaults(func=cmd_ingest)

    sub.add_parser("stats", help="database row counts").set_defaults(func=cmd_stats)
    sub.add_parser("companies", help="list companies").set_defaults(func=cmd_companies)
    sub.add_parser(
        "dedupe", help="merge different names of the same company (run after updating the alias table)"
    ).set_defaults(func=cmd_dedupe)
    sub.add_parser(
        "prune", help="remove unnamed targets and orphan companies"
    ).set_defaults(func=cmd_prune)

    show = sub.add_parser("show", help="relationships of one company")
    show.add_argument("company", help="ticker or name")
    show.add_argument("--evidence", action="store_true", help="show source text")
    show.add_argument("--min-confidence", type=float, default=0.0)
    show.set_defaults(func=cmd_show)

    path = sub.add_parser("path", help="shortest path between two companies")
    path.add_argument("source")
    path.add_argument("target")
    path.add_argument("--evidence", action="store_true")
    path.add_argument("--min-confidence", type=float, default=0.0)
    path.set_defaults(func=cmd_path)

    central = sub.add_parser("central", help="most central companies")
    central.add_argument("--top", type=int, default=20)
    central.add_argument("--min-confidence", type=float, default=0.0)
    central.set_defaults(func=cmd_central)

    sub.add_parser("ui", help="launch the desktop app (Electron)").set_defaults(func=cmd_ui)

    api = sub.add_parser("api", help="start the FastAPI backend (127.0.0.1 only)")
    api.add_argument("--port", type=int, default=8765)
    api.add_argument("--token", default=None,
                     help="require the X-MGT-Token header (default: environment variable MGT_API_TOKEN)")
    api.set_defaults(func=cmd_api)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _setup_logging(args.verbose)
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
