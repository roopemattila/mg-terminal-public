"""Institutional holders from the SEC Form 13F dataset.

13F is per fund: every asset manager with over $100M
reports its holdings quarterly. A company's holders can only be found by
inverting the whole dataset, so the SEC's ready quarterly dataset is downloaded
(zip, hundreds of megabytes) and each company's largest holders are collected from it.

13F has no ticker, only the CUSIP and the issuer name.
Companies are matched by name with the same normalization as elsewhere in the project.

    python scripts/build_holders.py              # latest dataset
    python scripts/build_holders.py --zip path   # an already downloaded file

The downloaded zip is kept in data/cache/13f/. Output:
data/derived/holders.parquet (25 largest holders per company).
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import httpx  # noqa: E402
import pandas as pd  # noqa: E402

from mgterminal.config import get_config  # noqa: E402
from mgterminal.fetch.derived import DERIVED_DIR, load_table, table_path  # noqa: E402
from mgterminal.resolve.names import canonical_key  # noqa: E402

INDEX_URL = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
CACHE = ROOT / "data" / "cache" / "13f"
TOP = 25
MIN_HOLDERS = 10

# State and class suffixes of 13F names: "BERKSHIRE HATHAWAY INC DEL".
STATE_SUFFIX = re.compile(
    r"(?:\s+(?:DEL|NEW|MD|PA|VA|OHIO|ORE|MASS|WIS|MINN|CALIF|TEX|FLA|IND|NC|N\s?Y|N\s?J|"
    r"COLO|GA|ILL|MICH|NEV|ARIZ|CONN|TENN|LA|MO|KY|UTAH|OKLA|IOWA|KANS|WASH|CL\s+[A-C]|COM))+$",
    re.IGNORECASE,
)


# 13F names are abbreviated and often truncated ("COSTCO WHSL CORP NEW").
ABBREVIATIONS = {
    "INTL": "INTERNATIONAL", "HLDGS": "HOLDINGS", "HLDG": "HOLDING", "WHSL": "WHOLESALE",
    "SYS": "SYSTEMS", "PPTY": "PROPERTY", "PPTYS": "PROPERTIES", "FINL": "FINANCIAL",
    "SVCS": "SERVICES", "SVC": "SERVICE", "TECH": "TECHNOLOGIES", "TECHNOLOGY": "TECHNOLOGIES",
    "LABS": "LABORATORIES", "INDS": "INDUSTRIES", "MGMT": "MANAGEMENT", "ELEC": "ELECTRIC",
    "AMERN": "AMERICAN", "AMER": "AMERICAN", "NATL": "NATIONAL", "RLTY": "REALTY",
    "TR": "TRUST", "INVT": "INVESTMENT", "MKTS": "MARKETS", "MATLS": "MATERIALS",
    "RES": "RESOURCES", "GRP": "GROUP", "COMMUNICATNS": "COMMUNICATIONS", "PWR": "POWER",
    "CTRS": "CENTERS", "BANCORPORATION": "BANCORP", "SOLUTIONS": "SOLUTIONS", "GEN": "GENERAL",
    "PROCESSNG": "PROCESSING", "MFG": "MANUFACTURING", "PHARMACEUTICALS": "PHARMACEUTICALS",
}
_TOKEN = re.compile(r"[A-Za-z0-9]+")


def expand(name: str) -> str:
    return _TOKEN.sub(lambda m: ABBREVIATIONS.get(m.group(0).upper(), m.group(0)), name or "")


def issuer_key(name: str) -> str:
    return canonical_key(expand(STATE_SUFFIX.sub("", name or "").strip()))


def match_issuer(key: str, by_key: dict[str, dict], keys_sorted: list[str]) -> dict | None:
    """Exact match, otherwise an unambiguous prefix match (13F truncates long names)."""
    if key in by_key:
        return by_key[key]
    if len(key) < 8:
        return None
    hits = [k for k in keys_sorted if k.startswith(key) or (len(k) >= 8 and key.startswith(k))]
    return by_key[hits[0]] if len(hits) == 1 else None


def download_latest(client: httpx.Client) -> Path:
    html = client.get(INDEX_URL).text
    links = re.findall(r'href="([^"]+_form13f\.zip)"', html, re.IGNORECASE)
    if not links:
        raise RuntimeError("no links to 13F datasets found")
    url = "https://www.sec.gov" + links[0] if links[0].startswith("/") else links[0]
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / url.rsplit("/", 1)[-1]
    if target.exists():
        print(f"using downloaded: {target.name}")
        return target
    print(f"downloading {url}")
    tmp = target.with_suffix(".part")
    with client.stream("GET", url) as response:
        response.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in response.iter_bytes(1 << 20):
                fh.write(chunk)
    tmp.replace(target)
    print(f"downloaded {target.stat().st_size / 1e6:.0f} MB")
    return target


def read_tsv(archive: zipfile.ZipFile, name: str, columns: list[str]) -> pd.DataFrame:
    member = next(n for n in archive.namelist() if n.upper().endswith(name))
    with archive.open(member) as fh:
        return pd.read_csv(fh, sep="\t", usecols=columns, dtype=str, low_memory=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    started = time.time()

    if args.zip:
        path = args.zip
    else:
        headers = {"User-Agent": get_config().sec_user_agent}
        with httpx.Client(headers=headers, timeout=120, follow_redirects=True) as client:
            path = download_latest(client)

    with zipfile.ZipFile(path) as archive:
        submissions = read_tsv(archive, "SUBMISSION.TSV",
                               ["ACCESSION_NUMBER", "SUBMISSIONTYPE", "PERIODOFREPORT", "CIK"])
        cover = read_tsv(archive, "COVERPAGE.TSV", ["ACCESSION_NUMBER", "FILINGMANAGER_NAME"])
        info = read_tsv(archive, "INFOTABLE.TSV",
                        ["ACCESSION_NUMBER", "NAMEOFISSUER", "CUSIP", "VALUE", "SSHPRNAMT",
                         "SSHPRNAMTTYPE", "PUTCALL"])
    print(f"read: {len(info):,} holding rows, {len(submissions):,} filings")

    # Only original filings from the most common reporting period; amendments
    # (13F-HR/A) often contain only the changes and would count holdings twice.
    subs = submissions[submissions["SUBMISSIONTYPE"] == "13F-HR"]
    period = subs["PERIODOFREPORT"].mode().iloc[0]
    subs = subs[subs["PERIODOFREPORT"] == period]
    subs = subs.merge(cover, on="ACCESSION_NUMBER", how="left")
    # The same manager can file the same period twice; the latest wins.
    subs = subs.sort_values("ACCESSION_NUMBER").drop_duplicates("CIK", keep="last")

    holdings = info[info["ACCESSION_NUMBER"].isin(subs["ACCESSION_NUMBER"])]
    holdings = holdings[holdings["PUTCALL"].isna() & (holdings["SSHPRNAMTTYPE"] == "SH")]
    holdings = holdings.assign(
        value=pd.to_numeric(holdings["VALUE"], errors="coerce"),
        shares=pd.to_numeric(holdings["SSHPRNAMT"], errors="coerce"),
    ).merge(subs[["ACCESSION_NUMBER", "FILINGMANAGER_NAME"]], on="ACCESSION_NUMBER")

    # CUSIP -> most common name -> database company.
    profiles = load_table("profiles")
    if profiles.empty:
        print("run scripts/build_market_data.py first", file=sys.stderr)
        return 1
    by_key: dict[str, dict] = {}
    for row in profiles.itertuples(index=False):
        by_key.setdefault(issuer_key(row.name), {"ticker": row.ticker, "cik": row.cik})
    # Most common name per CUSIP (some rows lack a name entirely).
    counts = (holdings.dropna(subset=["NAMEOFISSUER"])
              .groupby(["CUSIP", "NAMEOFISSUER"]).size().reset_index(name="n")
              .sort_values("n").drop_duplicates("CUSIP", keep="last"))
    cusip_names = dict(zip(counts["CUSIP"], counts["NAMEOFISSUER"]))
    keys_sorted = sorted(by_key)
    cusip_company = {c: match_issuer(issuer_key(n), by_key, keys_sorted) for c, n in cusip_names.items()}
    cusip_company = {c: v for c, v in cusip_company.items() if v}
    holdings = holdings[holdings["CUSIP"].isin(cusip_company)]
    holdings["ticker"] = holdings["CUSIP"].map(lambda c: cusip_company[c]["ticker"])
    holdings["cik"] = holdings["CUSIP"].map(lambda c: cusip_company[c]["cik"])

    grouped = (holdings.groupby(["ticker", "cik", "FILINGMANAGER_NAME"], as_index=False)
               .agg(value=("value", "sum"), shares=("shares", "sum")))
    totals = grouped.groupby("ticker").agg(total_value=("value", "sum"), holders=("value", "size"))
    # Fewer than 10 holders for a listed company almost always means a wrong name match
    # (e.g. GE -> a small "General Electric ..." security); rejected.
    totals = totals[totals["holders"] >= MIN_HOLDERS]
    grouped = grouped.merge(totals, on="ticker")
    grouped["rank"] = grouped.groupby("ticker")["value"].rank(ascending=False, method="first")
    top = grouped[grouped["rank"] <= TOP].rename(columns={"FILINGMANAGER_NAME": "manager"})
    # In the dataset the period is formatted "30-JUN-2026"; elsewhere in the project ISO.
    period_iso = pd.to_datetime(period, format="%d-%b-%Y").date().isoformat()
    top = top.assign(period=period_iso).sort_values(["ticker", "rank"])

    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    tmp = table_path("holders").with_suffix(".tmp")
    top.to_parquet(tmp, index=False)
    tmp.replace(table_path("holders"))
    print(f"period {period}: {top['ticker'].nunique()} companies, {len(cusip_company)} CUSIPs "
          f"matched, {time.time() - started:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
