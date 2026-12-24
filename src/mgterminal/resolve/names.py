"""Merging company names into a single entity.

The same company appears in filings under many names: "Alphabet Inc.", "Google",
"Google LLC". This module normalizes names, uses a hand-maintained
alias table and relies on SEC CIK numbers whenever they are available.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# Suffixes describing the legal form, which do not distinguish companies.
LEGAL_SUFFIXES = (
    "incorporated", "inc", "corporation", "corp", "company", "co",
    "limited", "ltd", "llc", "llp", "lp", "plc", "nv", "bv", "sa", "se",
    "ag", "gmbh", "kk", "ab", "as", "oyj", "oy", "spa", "srl", "pte",
    "holdings", "holding", "group", "international", "worldwide",
    "technologies", "technology", "tech", "industries", "enterprises",
    "systems", "solutions", "laboratories", "labs", "partners",
    "com", "the", "and", "of",
)

# Common spellings that refer to the same company.
# Keys and values are in the form produced by normalize_name().
ALIASES: dict[str, str] = {
    "google": "alphabet",
    "youtube": "alphabet",
    "facebook": "meta platforms",
    "instagram": "meta platforms",
    "tsmc": "taiwan semiconductor manufacturing",
    "taiwan semiconductor": "taiwan semiconductor manufacturing",
    "aws": "amazon",
    "amazon web services": "amazon",
    "foxconn": "hon hai precision industry",
    "hon hai": "hon hai precision industry",
    "samsung electronics": "samsung",
    # Brand name in filings (IREN, NVIDIA); SEC name Super Micro Computer (SMCI).
    "supermicro": "super micro computer",
    # Listed in 2026 (SPCX); the SEC name is the legal one, filings use the brand name.
    "spacex": "space exploration technologies",
    "jpmorgan": "jpmorgan chase",
    "jp morgan": "jpmorgan chase",
    "walmart stores": "walmart",
    "berkshire hathaway energy": "berkshire hathaway",
    "microsoft azure": "microsoft",
    # Abbreviations that filings use interchangeably with the full name.
    "amd": "advanced micro devices",
    "hpe": "hewlett packard enterprise",
    "ibm": "international business machines",
    "ge": "general electric",
    "gm": "general motors",
    "p and g": "procter and gamble",
    "pandg": "procter and gamble",
    "micron": "micron technology",
    "arm": "arm holdings",
    "nxp": "nxp semiconductors",
    "ti": "texas instruments",
    "bofa": "bank of america",
}

SIMILARITY_THRESHOLD = 0.92
MIN_FUZZY_LENGTH = 6
_DIGITS = re.compile(r"\d+")

# How a filing refers to itself. These are replaced with the filer's name.
SELF_REFERENCES = frozenset(
    (
        "the company", "company", "the registrant", "registrant", "the issuer",
        "issuer", "the corporation", "we", "us", "our", "the group", "the firm",
    )
)

# An unnamed counterparty is not a node: "one customer accounted for 24%..."
# describes concentration but not who the customer is.
GENERIC_COUNTERPARTS = frozenset(
    (
        "customers", "suppliers", "competitors", "vendors", "clients",
        "subsidiaries", "partners", "distributors", "resellers", "customer",
        "supplier", "competitor", "vendor", "client", "subsidiary", "partner",
        "unnamed", "unknown", "none", "n a", "not disclosed", "various",
    )
)

_QUANTIFIERS = frozenset(
    (
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "a", "an", "the", "some", "several", "certain", "various",
        "other", "another", "many", "most", "few", "no", "single", "our", "its",
        "their", "each", "both", "all", "more", "or",
    )
)

# Descriptive words that do not make a name a company: "one DIRECT customer".
_DESCRIPTORS = frozenset(
    (
        "and", "major", "significant", "large", "largest", "key", "top", "main",
        "primary", "principal", "direct", "indirect", "new", "existing",
        "end", "third", "party", "global", "international", "domestic",
        "commercial", "strategic", "important", "limited", "number", "of",
        "ai", "cloud", "hyperscale", "hyperscaler", "public", "private",
        "sector", "automotive", "consumer", "industrial", "enterprise",
        "government", "channel", "internal", "external", "original",
        "equipment", "device", "system", "contract", "independent", "named",
        "unnamed", "research", "deployment", "model", "neocloud", "ecosystem",
        "services", "service", "network", "regional", "national", "local",
    )
)

# Category head word. If a name ends with one and has no proper noun,
# it is a group, not a company: "AI model makers", "system integrators".
_CATEGORY_HEADS = frozenset(
    (
        "customer", "customers", "supplier", "suppliers", "vendor", "vendors",
        "client", "clients", "distributor", "distributors", "reseller",
        "resellers", "partner", "partners", "competitor", "competitors",
        "manufacturer", "manufacturers", "contractor", "contractors",
        "subsidiary", "subsidiaries", "company", "companies", "entity",
        "entities", "affiliate", "affiliates", "party", "parties", "producer",
        "producers", "carrier", "carriers", "provider", "providers",
        "licensee", "licensees", "licensor", "licensors", "maker", "makers",
        "builder", "builders", "integrator", "integrators", "enterprise",
        "enterprises", "startup", "startups", "buyer", "buyers", "user",
        "users", "operator", "operators", "hyperscaler", "hyperscalers",
        "firm", "firms", "business", "businesses", "organization",
        "organizations", "institution", "institutions", "player", "players",
    )
)

# Industry acronyms that models offer as company names.
_CATEGORY_ACRONYMS = frozenset(
    (
        "csp", "csps", "aib", "aibs", "odm", "odms", "oem", "oems", "isv",
        "isvs", "msp", "msps", "var", "vars", "si", "sis", "cm", "cms",
        "hpc", "smb", "smbs", "sme", "smes",
    )
)


def basic_normalize(name: str) -> str:
    """Light normalization without removing the legal form.

    canonical_key() reduces "The Company" to "the", so detecting generic
    phrases needs its own, less aggressive form.
    """
    text = strip_accents(name).lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_self_reference(name: str) -> bool:
    """Does the name refer to the filer itself?"""
    return basic_normalize(name) in SELF_REFERENCES


def is_generic(name: str) -> bool:
    """Is the name an unnamed counterparty or otherwise unfit to be a node?

    A group is not a node: "one direct customer", "AI model makers" and "CSPs"
    describe concentration but not who the counterparty is. Detection
    requires that EVERY word of the name is a generic word - so "Bain Capital
    Partners" and "Customer Experience Partners Inc." are kept.
    """
    key = basic_normalize(name)
    if not key or len(key) < 2:
        return True
    if key in SELF_REFERENCES or key in GENERIC_COUNTERPARTS:
        return True

    words = key.split()
    if not words:
        return True
    if len(words) == 1 and words[0] in _CATEGORY_ACRONYMS:
        return True

    if words[-1] not in _CATEGORY_HEADS:
        return False

    # Rule 1: every word is a known generic word.
    common = _QUANTIFIERS | _DESCRIPTORS | _CATEGORY_HEADS | _CATEGORY_ACRONYMS
    if all(word in common for word in words):
        return True

    # Rule 2: capital letters. A company name contains a proper noun, so it has
    # a capital letter ("Bain Capital Partners"). A generic phrase in a filing is
    # lower case ("certain manufacturing vendors", "third-party cellular
    # network carriers"), and a hand-maintained word list cannot cover
    # every qualifier.
    body = name.strip()
    if body and not any(ch.isupper() for ch in body[1:]):
        return True

    return False


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_name(name: str) -> str:
    """Reduce a name to a comparable form.

    Removes accents, punctuation and legal-form suffixes.
    """
    text = strip_accents(name).lower()
    # Official SEC names end with the state of incorporation:
    # "QUALCOMM INC/DE" and "BERKSHIRE HATHAWAY INC /DE/". Without removing it
    # the filer does not match the name other filings use for it.
    text = re.sub(r"\s*/\s*[a-z]{2}\s*/?\s*$", " ", text)
    # Initialisms into one word: "S.A." -> "sa", "J.P." -> "jp".
    text = re.sub(r"(?<![a-z0-9])([a-z])\.", r"\1", text)
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    words = text.split()
    # Strip suffixes from the end, but never empty the name entirely.
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    # "The Coca-Cola Company" -> "coca cola"
    while len(words) > 1 and words[0] in ("the",):
        words.pop(0)

    return " ".join(words)


def canonical_key(name: str) -> str:
    """Normalize the name and apply the alias table."""
    normalized = normalize_name(name)
    seen: set[str] = set()
    while normalized in ALIASES and normalized not in seen:
        seen.add(normalized)
        normalized = normalize_name(ALIASES[normalized])
    return normalized


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


@dataclass
class Company:
    """One entity that all of its name variants point to."""

    id: str
    name: str
    ticker: str | None = None
    cik: int | None = None
    sector: str | None = None
    aliases: set[str] = field(default_factory=set)

    def add_alias(self, raw_name: str) -> None:
        self.aliases.add(raw_name.strip())


class CompanyResolver:
    """Maps name variants to entities.

    Order: CIK -> ticker -> alias table and normalized name -> fuzzy match.
    A new entity is created only when none of these match.
    """

    def __init__(self) -> None:
        self._by_id: dict[str, Company] = {}
        self._by_key: dict[str, str] = {}
        self._by_cik: dict[int, str] = {}
        self._by_ticker: dict[str, str] = {}

    # ------------------------------------------------------------ registration

    def register(
        self,
        name: str,
        *,
        ticker: str | None = None,
        cik: int | None = None,
        sector: str | None = None,
    ) -> Company:
        """Add or complete a known company (e.g. from the SEC ticker list)."""
        company = self._lookup(name, ticker=ticker, cik=cik)
        if company is None:
            key = canonical_key(name)
            company = Company(id=key or name.lower(), name=name.strip())
            self._by_id[company.id] = company
        else:
            # The official name wins over a form extracted from text.
            if cik is not None and company.cik is None:
                company.name = name.strip()

        company.add_alias(name)
        if ticker and not company.ticker:
            company.ticker = ticker.upper()
        if cik and not company.cik:
            company.cik = int(cik)
        if sector and not company.sector:
            company.sector = sector

        self._index(company, name)
        return company

    def _index(self, company: Company, *names: str) -> None:
        self._by_id[company.id] = company
        for name in (*names, company.name, *company.aliases):
            key = canonical_key(name)
            if key:
                self._by_key[key] = company.id
        if company.cik is not None:
            self._by_cik[company.cik] = company.id
        if company.ticker:
            self._by_ticker[company.ticker.upper()] = company.id

    # ---------------------------------------------------------------- lookup

    def _lookup(
        self,
        name: str,
        *,
        ticker: str | None = None,
        cik: int | None = None,
    ) -> Company | None:
        if cik is not None and int(cik) in self._by_cik:
            return self._by_id[self._by_cik[int(cik)]]
        if ticker and ticker.upper() in self._by_ticker:
            return self._by_id[self._by_ticker[ticker.upper()]]

        key = canonical_key(name)
        if not key:
            return None
        if key in self._by_key:
            return self._by_id[self._by_key[key]]

        return self._fuzzy_lookup(key)

    def _fuzzy_lookup(self, key: str) -> Company | None:
        """Fallback for typos and abbreviations.

        This runs for every unknown name, and there are as many candidates
        as there are entities in the database. Without pre-filtering the cost is quadratic:
        with 14,000 companies, loading the database alone took 21 minutes.

        Two filters, both exact - the result is the same as with a full
        comparison:
          * Length bound. The SequenceMatcher ratio is at most
            2*min/(a+b), so a name of very different length cannot pass the threshold.
          * quick_ratio / real_quick_ratio are cheap upper bounds
            for the actual ratio.
        """
        if len(key) < MIN_FUZZY_LENGTH:
            return None

        # 2*min/(min+max) >= threshold  <=>  min/max >= threshold/(2-threshold)
        ratio_bound = SIMILARITY_THRESHOLD / (2 - SIMILARITY_THRESHOLD)
        low = len(key) * ratio_bound
        high = len(key) / ratio_bound

        matcher = SequenceMatcher()
        matcher.set_seq2(key)
        # Numbers distinguish entities ("IE US Hardware 1" vs "... 3", "Fund II"):
        # otherwise near-identical names were merged (IREN Exhibit 21).
        digits = _DIGITS.findall(key)

        best_id: str | None = None
        best_score = SIMILARITY_THRESHOLD
        for candidate_key, company_id in self._by_key.items():
            length = len(candidate_key)
            if length < MIN_FUZZY_LENGTH or length < low or length > high:
                continue
            if _DIGITS.findall(candidate_key) != digits:
                continue
            matcher.set_seq1(candidate_key)
            if matcher.real_quick_ratio() <= best_score:
                continue
            if matcher.quick_ratio() <= best_score:
                continue
            score = matcher.ratio()
            if score > best_score:
                best_score = score
                best_id = company_id
        return self._by_id[best_id] if best_id else None

    def load(
        self,
        name: str,
        *,
        ticker: str | None = None,
        cik: int | None = None,
        sector: str | None = None,
        company_id: str | None = None,
    ) -> Company:
        """Add a known entity WITHOUT a lookup.

        Rows loaded from the database are already separate entities, so
        they need not be compared with each other. register() would run a
        fuzzy lookup against all previous ones, which is quadratic.
        """
        identifier = company_id or canonical_key(name) or name.lower()
        company = self._by_id.get(identifier)
        if company is None:
            company = Company(id=identifier, name=name.strip())
        if ticker and not company.ticker:
            company.ticker = ticker.upper()
        if cik and not company.cik:
            company.cik = int(cik)
        if sector and not company.sector:
            company.sector = sector
        company.add_alias(name)
        self._index(company, name)
        return company

    def resolve(
        self,
        name: str,
        *,
        ticker: str | None = None,
        cik: int | None = None,
        create: bool = True,
    ) -> Company | None:
        """Return the entity matching the name, creating one if needed."""
        company = self._lookup(name, ticker=ticker, cik=cik)
        if company is not None:
            company.add_alias(name)
            self._index(company, name)
            return company
        if not create:
            return None
        return self.register(name, ticker=ticker, cik=cik)

    # ------------------------------------------------------------- helpers

    @property
    def companies(self) -> list[Company]:
        return list(self._by_id.values())

    def seed_from_ticker_map(self, ticker_map: dict[str, dict]) -> None:
        """Prefill from the official SEC ticker list (ticker -> cik, title)."""
        for entry in ticker_map.values():
            self.register(entry["title"], ticker=entry["ticker"], cik=entry["cik"])
