"""SEC EDGAR API client.

Follows the SEC requirements:
  * a User-Agent header with contact details
  * at most 10 requests per second (default 8)
  * downloaded documents are cached on disk so nothing is fetched twice
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import httpx

from ..config import Config, get_config
from .ratelimit import RateLimiter

log = logging.getLogger(__name__)

TICKER_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data"


@dataclass
class Filing:
    """A single EDGAR filing."""

    cik: int
    company_name: str
    ticker: str | None
    form: str
    accession: str
    filing_date: str
    report_date: str
    primary_document: str
    fiscal_year: int | None = None
    documents: dict[str, str] = field(default_factory=dict)

    @property
    def filing_id(self) -> str:
        """Stable identifier used to trace evidence."""
        return self.accession

    @property
    def accession_nodash(self) -> str:
        return self.accession.replace("-", "")

    @property
    def base_url(self) -> str:
        return f"{ARCHIVE_BASE}/{self.cik}/{self.accession_nodash}"

    @property
    def primary_url(self) -> str:
        return f"{self.base_url}/{self.primary_document}"


# The SEC ticker list points to a new holding company before it has filed
# any reports. XOM: ExxonMobil Holdings Corp (2115436, 2026) -> Exxon Mobil Corp.
PREDECESSOR_CIKS: dict[str, int] = {"XOM": 34088}


class EdgarClient:
    """Rate-limited and cached HTTP client for EDGAR."""

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or get_config()
        user_agent = self.config.require_sec_user_agent()
        self.cache_dir = self.config.cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._limiter = RateLimiter(self.config.sec_rate_limit)
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept-Encoding": "gzip, deflate",
            },
            timeout=30.0,
            follow_redirects=True,
        )
        self._ticker_map: dict[str, dict[str, Any]] | None = None

    # ------------------------------------------------------------------ HTTP

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> EdgarClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
        tail = url.rsplit("/", 1)[-1] or "doc"
        name = re.sub(r"[^A-Za-z0-9._-]", "_", tail)[:60]
        return self.cache_dir / f"{digest}_{name}"

    def get(self, url: str, *, use_cache: bool = True, retries: int = 3,
            store: bool = True) -> str:
        """Fetch a URL as text. Uses the disk cache if the content was fetched before.

        store=False skips saving the response: in bulk fetches the raw
        data is not needed afterwards and would take gigabytes.
        """
        cache_path = self._cache_path(url)
        if use_cache and cache_path.exists():
            log.debug("cache hit: %s", url)
            return cache_path.read_text(encoding="utf-8", errors="replace")

        last_error: Exception | None = None
        for attempt in range(retries):
            self._limiter.wait()
            try:
                response = self._client.get(url)
                if response.status_code == 429:
                    wait = 2**attempt
                    log.warning("SEC returned 429, waiting %s s", wait)
                    time.sleep(wait)
                    continue
                if 400 <= response.status_code < 500:
                    # Permanent error (e.g. 404: the company has no XBRL facts).
                    # Retrying does not help and would cost 7 s of waiting.
                    raise RuntimeError(f"EDGAR {response.status_code}: {url}")
                response.raise_for_status()
                text = response.text
                if store:
                    cache_path.write_text(text, encoding="utf-8", errors="replace")
                return text
            except httpx.HTTPError as exc:
                last_error = exc
                log.warning("request failed (%s/%s): %s", attempt + 1, retries, exc)
                time.sleep(2**attempt)

        raise RuntimeError(f"EDGAR request failed: {url}") from last_error

    def get_json(self, url: str, *, use_cache: bool = True, store: bool = True) -> Any:
        return json.loads(self.get(url, use_cache=use_cache, store=store))

    # -------------------------------------------------------------- tickerit

    def ticker_map(self, *, refresh: bool = False) -> dict[str, dict[str, Any]]:
        """Ticker -> {cik, title, ticker}. The official SEC list."""
        if self._ticker_map is not None and not refresh:
            return self._ticker_map

        raw = self.get_json(TICKER_URL, use_cache=not refresh)
        mapping: dict[str, dict[str, Any]] = {}
        for entry in raw.values():
            ticker = str(entry["ticker"]).upper()
            mapping[ticker] = {
                "cik": int(entry["cik_str"]),
                "title": entry["title"],
                "ticker": ticker,
            }
        self._ticker_map = mapping
        return mapping

    def resolve_ticker(self, ticker: str) -> dict[str, Any]:
        """Ticker -> CIK and official name."""
        key = ticker.strip().upper()
        mapping = self.ticker_map()
        if key not in mapping:
            raise KeyError(f"Ticker not found in the SEC list: {ticker}")
        return mapping[key]

    # ------------------------------------------------------------ filings

    def submissions(self, cik: int, *, fresh: bool = False) -> dict[str, Any]:
        """The company's filing list. fresh=True bypasses the cache (checking for new filings)."""
        return self.get_json(SUBMISSIONS_URL.format(cik=cik), use_cache=not fresh)

    def list_filings(
        self,
        ticker: str,
        *,
        forms: Iterable[str] = ("10-K",),
        limit: int = 5,
        fresh: bool = False,
    ) -> list[Filing]:
        """List the company's latest filings of the given form types."""
        info = self.resolve_ticker(ticker)
        wanted = {f.upper() for f in forms}
        cik = info["cik"]
        data = self.submissions(cik, fresh=fresh)
        recent = data.get("filings", {}).get("recent", {})
        predecessor = PREDECESSOR_CIKS.get(info["ticker"].upper())
        if predecessor and not wanted & {f.upper() for f in recent.get("form", [])}:
            # A new holding company without filings: the filings are under the predecessor's CIK.
            cik = predecessor
            data = self.submissions(cik, fresh=fresh)
            recent = data.get("filings", {}).get("recent", {})

        filings: list[Filing] = []
        for i, form in enumerate(recent.get("form", [])):
            if form.upper() not in wanted:
                continue
            report_date = recent["reportDate"][i]
            filings.append(
                Filing(
                    cik=cik,
                    company_name=data.get("name", info["title"]),
                    ticker=info["ticker"],
                    form=form,
                    accession=recent["accessionNumber"][i],
                    filing_date=recent["filingDate"][i],
                    report_date=report_date,
                    primary_document=recent["primaryDocument"][i],
                    fiscal_year=int(report_date[:4]) if report_date else None,
                )
            )
            if len(filings) >= limit:
                break
        return filings

    def latest_10k(self, ticker: str) -> Filing:
        filings = self.list_filings(ticker, forms=("10-K",), limit=1)
        if not filings:
            raise LookupError(f"No 10-K filing found for {ticker}")
        return filings[0]

    # ------------------------------------------------------------ documents

    def filing_index(self, filing: Filing) -> list[dict[str, Any]]:
        """The filing's file list (includes exhibits, e.g. EX-21)."""
        index = self.get_json(f"{filing.base_url}/index.json")
        return index.get("directory", {}).get("item", [])

    def fetch_document(self, filing: Filing) -> str:
        """Download the primary document (the 10-K itself)."""
        return self.get(filing.primary_url)

    def exhibit_21_name(self, filing: Filing) -> str | None:
        """Find the Exhibit 21 file name.

        Primarily from the filing's SGML header, where the exhibit type
        (EX-21.1) is marked explicitly. File names vary by company
        ("a10-kexhibit211.htm", "subsidiariesofregistrant.htm"), so
        guessing from the name alone is not enough.
        """
        try:
            headers = html.unescape(
                self.get(f"{filing.base_url}/{filing.accession}-index-headers.html")
            )
            for block in headers.split("<DOCUMENT>")[1:]:
                doc_type = re.search(r"<TYPE>([^\s<]+)", block)
                filename = re.search(r"<FILENAME>([^\s<]+)", block)
                if doc_type and filename and doc_type.group(1).upper().startswith("EX-21"):
                    return filename.group(1)
        except Exception as exc:  # noqa: BLE001 - fallback below
            log.debug("reading the header file failed: %s", exc)

        # Fallback: infer from the file name.
        for item in self.filing_index(filing):
            name = str(item.get("name", ""))
            lowered = name.lower()
            if not lowered.endswith((".htm", ".html", ".txt")):
                continue
            if re.search(r"ex-?21|exhibit-?21|subsidiar", lowered):
                return name
        return None

    def exhibit_names(self, filing: Filing, prefix: str) -> list[str]:
        """Exhibit file names from the SGML header by type prefix (e.g. "EX-99")."""
        try:
            headers = html.unescape(self.get(f"{filing.base_url}/{filing.accession}-index-headers.html"))
        except Exception as exc:  # noqa: BLE001
            log.debug("reading the header file failed: %s", exc)
            return []
        out = []
        for block in headers.split("<DOCUMENT>")[1:]:
            doc_type = re.search(r"<TYPE>([^\s<]+)", block)
            filename = re.search(r"<FILENAME>([^\s<]+)", block)
            if doc_type and filename and doc_type.group(1).upper().startswith(prefix.upper()) \
                    and filename.group(1).lower().endswith((".htm", ".html", ".txt")):
                out.append(filename.group(1))
        return out

    def fetch_exhibit_21(self, filing: Filing) -> str | None:
        """Download Exhibit 21 (list of subsidiaries) if it is a separate file."""
        name = self.exhibit_21_name(filing)
        return self.get(f"{filing.base_url}/{name}") if name else None
