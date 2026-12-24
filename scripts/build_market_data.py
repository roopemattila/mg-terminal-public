"""Fetch financials and profiles for all listed companies in the database.

The output goes to `data/derived/*.parquet` files - not the database, so
the run does not compete for the database's single write slot and cannot break it.
Raw companyfacts files are not stored (gigabytes); only the parsed
figures, a few megabytes in total.

    python scripts/build_market_data.py            # all listed companies
    python scripts/build_market_data.py --limit 20 # trial

The run takes 5-10 minutes (about 1900 SEC requests, at most 8 per second).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402

from mgterminal.config import get_config  # noqa: E402
from mgterminal.fetch.derived import DERIVED_DIR, table_path  # noqa: E402
from mgterminal.fetch.edgar import EdgarClient  # noqa: E402
from mgterminal.fetch.financials import (  # noqa: E402
    fetch_companyfacts,
    parse_companyfacts,
    parse_quarterly,
    parse_ttm,
    shares_outstanding,
)
from mgterminal.store.db import snapshot_database  # noqa: E402


def listed_companies() -> list[dict]:
    path, _ = snapshot_database(get_config().db_path, Path(tempfile.gettempdir()) / "mgterminal-query")
    conn = duckdb.connect(str(path), read_only=True)
    try:
        rows = conn.execute(
            "SELECT id, name, ticker, cik FROM companies "
            "WHERE ticker IS NOT NULL AND cik IS NOT NULL ORDER BY ticker"
        ).fetchall()
    finally:
        conn.close()
    seen, out = set(), []
    for cid, name, ticker, cik in rows:
        if int(cik) in seen:
            continue
        seen.add(int(cik))
        out.append({"id": cid, "name": name, "ticker": ticker, "cik": int(cik)})
    return out


def sp500_by_cik() -> dict[int, dict]:
    path = ROOT / "data" / "sp500.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return {int(r["CIK"]): r for r in csv.DictReader(fh) if r.get("CIK")}


def business_country(submissions: dict) -> str | None:
    """Headquarters country from the SEC address data.

    US companies have a state code in the field (CA), foreign ones the country name
    (TSMC: country = "Taiwan", isForeignLocation = 1).
    """
    address = (submissions.get("addresses") or {}).get("business") or {}
    if address.get("isForeignLocation"):
        return address.get("country") or address.get("stateOrCountryDescription") or None
    state = address.get("stateOrCountry") or ""
    return "United States" if len(state) == 2 and state.isalpha() else None


def add_yahoo_shares(profiles: list[dict], *, pause: float = 0.6) -> None:
    """Yahoo's share count for each (profiles[i]["shares_yahoo"]).

    The SEC cover page share count is wrong for some companies (BRK-B, MA, V,
    SPG). Fetched sequentially with pauses: a parallel burst of ~950 fetches triggered
    Yahoo's rate limit (HTTP 429). When limited, wait and retry.
    """
    from mgterminal.fetch.prices import quote

    done = 0
    for profile in profiles:
        ticker = profile.get("ticker")
        if not ticker:
            continue
        for attempt in range(3):
            try:
                profile["shares_yahoo"] = quote(ticker).get("shares")
                break
            except Exception as exc:  # noqa: BLE001
                if "Rate" in type(exc).__name__ or "429" in str(exc):
                    time.sleep(30 * (attempt + 1))
                    continue
                profile["shares_yahoo"] = None
                break
        done += 1
        if done % 100 == 0:
            print(f"Yahoo share counts {done}/{len(profiles)}", flush=True)
        time.sleep(pause)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=0, help="only the first n (trial)")
    parser.add_argument("--out", type=Path, default=DERIVED_DIR)
    parser.add_argument("--no-yahoo", action="store_true",
                        help="do not fetch Yahoo share counts (faster, ~10 min less)")
    args = parser.parse_args()

    companies = listed_companies()
    if args.limit:
        companies = companies[: args.limit]
    gics = sp500_by_cik()
    args.out.mkdir(parents=True, exist_ok=True)

    annual, quarterly, ttm, profiles, failures = [], [], [], [], []
    started = time.time()
    with EdgarClient() as client:
        for i, company in enumerate(companies, 1):
            cik = company["cik"]
            base = {"cik": cik, "ticker": company["ticker"]}
            sp = gics.get(cik, {})
            profile = {**base, "company_id": company["id"], "name": company["name"],
                       "gics_sector": sp.get("GICS Sector") or None,
                       "gics_sub_industry": sp.get("GICS Sub-Industry") or None,
                       "in_sp500": bool(sp)}
            try:
                sub = client.submissions(cik)
                profile.update({
                    "sic": str(sub.get("sic") or "") or None,
                    "sic_description": sub.get("sicDescription") or None,
                    "owner_org": sub.get("ownerOrg") or None,
                    "exchanges": ", ".join(dict.fromkeys(e for e in sub.get("exchanges") or [] if e)) or None,
                    "fiscal_year_end": sub.get("fiscalYearEnd") or None,
                    "country": business_country(sub),
                })
            except Exception as exc:  # noqa: BLE001 - one company does not crash the run
                failures.append((company["ticker"], "submissions", str(exc)[:80]))
            try:
                facts = fetch_companyfacts(client, cik, store=False)
                annual += [{**base, **r} for r in parse_companyfacts(facts, years=5)]
                quarterly += [{**base, **r} for r in parse_quarterly(facts, quarters=8)]
                t = parse_ttm(facts)
                if t:
                    ttm.append({**base, **t, "shares": shares_outstanding(facts)})
            except Exception as exc:  # noqa: BLE001 - e.g. a 20-F company has no us-gaap figures
                failures.append((company["ticker"], "companyfacts", str(exc)[:80]))
            profiles.append(profile)
            if i % 50 == 0 or i == len(companies):
                rate = i / (time.time() - started)
                print(f"{i}/{len(companies)}  {rate:.1f} companies/s  errors {len(failures)}", flush=True)

    if not args.no_yahoo:
        add_yahoo_shares(profiles)

    for name, rows in (("annual", annual), ("quarterly", quarterly), ("ttm", ttm), ("profiles", profiles)):
        frame = pd.DataFrame(rows)
        tmp = table_path(name, args.out).with_suffix(".tmp")
        frame.to_parquet(tmp, index=False)
        tmp.replace(table_path(name, args.out))
        print(f"{name:<10}{len(frame):>7} rows")
    (args.out / "meta.json").write_text(json.dumps({
        "built_at": time.strftime("%Y-%m-%d %H:%M"),
        "companies": len(companies),
        "failures": failures,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done in {time.time() - started:.0f} s, errors {len(failures)}")
    for f in failures[:15]:
        print("  ", *f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
