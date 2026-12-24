"""Read-time rule layer for `investment` relationships.

The language model uses the `investment` type in two wrong ways:

1. A portfolio position. "The five largest holdings in our common stock
   portfolio were Apple, Microsoft..." (Cincinnati Financial) says nothing
   about a relationship between companies - a portfolio position is not a
   strategic stake. The same goes for holdings of an asset manager's funds
   ("our investment in X (healthcare sector) held by Americas Fund XII") and an
   insurer's corporate bonds. These are dropped.
2. Wrong direction. The reporter is the company that received the investment:
   Coherent's filing "NVIDIA made a $2 billion investment in the Company" was
   stored as Coherent -> NVIDIA (investment), i.e. Coherent would own NVIDIA.

The database does not change: the rules run on every read (Store.relationships),
so improving the rules also fixes old data without re-extraction.

How a reversed row is shown: its type becomes `owner` and source/target stay
as they are. Rationale:
  * The schema defines `owner` = "target owns a stake in source", which is
    exactly this case. The prompt already maps "X holds a stake in us" -> owner,
    and the database already has correct owner rows from the same setup
    (SNDK -> WDC: "WDC held ... shares of the Company's common stock").
  * In every row the source is the filer. Keeping it unchanged keeps
    share_pct, filing_id and per-reporter filters consistent; swapping
    source/target would break that invariant.
  * The network view already handles owner rows correctly (flow: target ->
    source, INVERSE_ROLE owner <-> investment), so the view needs no changes.

The rules are deliberately cautious: an uncertain row returns "ok".
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from ..resolve.names import LEGAL_SUFFIXES, strip_accents

OK = "ok"
PORTFOLIO = "portfolio"
REVERSED = "reversed"
OTHER = "other"

# --- Investment portfolio -----------------------------------------------------

# Strong signs: the sentence describes a portfolio or fund regardless of where
# the target is mentioned in it.
_STRONG_PATTERNS = [
    # Equity portfolios of insurers and conglomerates
    r"\b(?:common )?stock portfolio\b",
    r"\bcommon equities portfolio\b",
    r"\blargest (?:single )?(?:common stock |equity )?(?:investment )?"
    r"(?:holdings?|exposures?)\b",
    r"\blargest single (?:common stock |equity )?investment\b",
    r"\bcorporate bonds\b",
    r"\binvestments? in (?:[\w.\-]+ ){0,5}?mutual funds?\b",
    # Pension fund and nuclear decommissioning trust investments
    r"\bwell-diversified\b",
    r"\bindex-linked\b",
    r"\bdecommissioning (?:trust )?funds?\b",
    r"\bNDTF\b",
    # Holdings of a private equity firm's funds
    r"\bheld (?:by|through) (?:our )?(?:consolidated )?(?:core )?"
    r"(?:private equity )?vehicles\b",
    # Flows into an asset manager's own funds ("Inflows were driven by ...")
    r"\binflows (?:were )?driven by\b",
    # Commitments to funds: "commitments to invest $125 million in limited
    # partnership interests", "... potential future investments ... in private equity funds"
    r"\bcommitments? (?:to invest|of potential future investments)\b.{0,80}?"
    r"\b(?:funds|limited partnership interests)\b",
    # Pension plan assets: "The plan also holds a portion of its assets in ..."
    r"\bthe plan (?:also )?holds\b",
    r"\binvestment objectives of the plan\b",
]
_STRONG_RE = re.compile("|".join(_STRONG_PATTERNS), re.IGNORECASE)
# Case-sensitive: a sector bracket "(healthcare sector)" /
# "(infrastructure: telecommunications sector)" is lowercase, a fund name is
# capitalized ("held by Americas Fund XII", but not "held by third party
# investors"), and a fund table vintage row "(Dec 2017 / Sep 2021)".
_STRONG_CASE_RE = re.compile(
    r"\((?:[a-z]+: )?[a-z][a-z ,&\-]* sector\)"
    r"|\bheld (?:by|through) (?:[A-Z][\w&\-]* ){1,4}(?:Fund|Investors)\b"
    r"|\((?:[A-Z][a-z]{2} )?\d{4} / (?:[A-Z][a-z]{2} )?\d{4}\)"
    # Fund table row: "BCRED-Blackstone Private Credit Fund (2021) (x)"
    r"|\bFund \(\d{4}\)"
)
# Weak signs: "investment portfolio" can be about something other than the
# target ("gain from the sale of our investment in Ampere, ..., gains from
# our investment portfolio related to our deferred compensation plan").
# Counts only when the target is close and not named as a separate investment.
_WEAK_RE = re.compile(
    r"\b(?:investment|equity|securities) portfolio\b", re.IGNORECASE
)
_WEAK_WINDOW = 160

# Signs of a genuine stake: these override the portfolio rule.
_STAKE_RE = re.compile(
    r"equity method|joint venture|significant influence|voting power"
    r"|minority (?:investment|interest|stake|ownership)|strategic (?:equity )?investment"
    r"|strategic partnership"
    r"|\d+(?:\.\d+)?\s*(?:%|percent)\s+(?:[\w\-]+\s+){0,3}"
    r"(?:interest|stake|ownership|owned)"
    r"|\bowns? (?:approximately |about )?\d+(?:\.\d+)?\s*% of"
    r"|\bowned (?:approximately )?\d+(?:\.\d+)?\s*% by",
    re.IGNORECASE,
)

# --- Wrong direction ----------------------------------------------------------

# The reporter's own stock: "our common stock", "the Company's Common Stock",
# "common stock of the company", "investment in the Company".
_OUR = r"(?:our|the Company[’']s)"
_OWN_STOCK = (
    rf"(?:{_OUR}\s+(?:[\w\-,]+\s+){{0,6}}?(?:stock|shares)\b"
    # "our shares of Sage common stock" is the target's stock, not the reporter's
    r"(?!\s+(?:of|in)\s+(?!the Company|us\b|our\b))"
    r"|(?:stock|shares) of (?:the Company|us)\b"
    r"|investments? in (?:the Company|us)\b"
    r"|(?:ownership )?interest in us\b)"
)
# Stock issuance: "issuance of Common Stock", "Series A Convertible Preferred Stock"
_ISSUED_STOCK = (
    rf"(?:{_OWN_STOCK}"
    r"|\b(?:Common Stock|Preferred Stock|common shares)\b"
    r"|\b(?:[A-Z][\w\-]* ){0,4}(?:Common|Preferred) Stock\b)"
)
_HOLD_VERB = (
    r"(?:owns?|owned|holds?|held|continues to hold|beneficially "
    r"(?:owns?|owned|holds?|held)|made (?:an? )?(?:[\w$\-.,]+ ){0,4}?investments?"
    r" in|purchased|acquired)"
)

# The reporter itself invests in the target -> never reversed.
_SELF_INVESTS_RE = re.compile(
    r"\b(?:we|the Company)\s+(?:\w+\s+){0,3}?(?:invested|purchased|acquired|"
    r"made (?:an? )?(?:[\w$\-.,]+ ){0,4}?investment)",
    re.IGNORECASE,
)

_GENERIC_FIRST_WORDS = {
    "the", "first", "national", "american", "general", "united", "global",
    "new", "china", "bank", "international", "public", "royal", "san",
    "north", "south", "east", "west", "great", "capital", "energy",
}


def _norm(text: str) -> str:
    return strip_accents(text or "")


def _aliases(name: str) -> list[str]:
    """Spellings of the target name that likely appear in the sentence.

    "NVIDIA CORP" -> NVIDIA CORP, NVIDIA; "JAB BevCo B.V." -> JAB BevCo, JAB.
    An abbreviation in brackets ("CHS Inc. (CHS)") is removed from the name.
    """
    base = re.sub(r"\s*\([^)]*\)\s*", " ", _norm(name)).strip()
    found: list[str] = []
    if len(base) >= 3:
        found.append(base)
    words = [w for w in re.split(r"[\s,]+", base) if w]
    while words and re.sub(r"[^a-z]", "", words[-1].lower()) in LEGAL_SUFFIXES:
        words.pop()
    if words:
        stripped = " ".join(words)
        if len(stripped) >= 3:
            found.append(stripped)
        first = re.sub(r"[^\w&\-]", "", words[0])
        if len(first) >= 3 and first.lower() not in _GENERIC_FIRST_WORDS:
            found.append(first)
    # Longest first, so the most specific regex alternative matches.
    return sorted(set(found), key=len, reverse=True)


def _alias_pattern(aliases: list[str]) -> str:
    """Name with flexible spacing: "Scotia Bank" also matches "Scotiabank"."""
    parts = []
    for alias in aliases:
        tokens = [re.escape(t) for t in re.split(r"[\s.,&\-]+", alias) if t]
        if tokens:
            parts.append(r"[\s.,&\-]*".join(tokens))
    return r"\b(?:" + "|".join(parts) + r")\b"


def _drop_overlapping(target_aliases: list[str], source_name: str) -> list[str]:
    """A short target alias that is also the start of the reporter's name is risky:
    "Hershey Trust Company" -> "Hershey" would match the reporter itself."""
    source_key = _norm(source_name).lower()
    source_words = set(re.findall(r"[a-z0-9]+", source_key))
    kept = []
    for alias in target_aliases:
        key = alias.lower()
        if " " not in key and key in source_words:
            continue
        kept.append(alias)
    return kept


def _source_possessive(source_name: str) -> str:
    aliases = _aliases(source_name)
    if not aliases:
        return ""
    return _alias_pattern(aliases) + r"[’']s\s+(?:[\w\-]+\s+){0,4}?(?:stock|shares)\b"


def _is_reversed(evidence: str, target_name: str, source_name: str) -> bool:
    aliases = _drop_overlapping(_aliases(target_name), source_name)
    if not aliases:
        return False
    target = _alias_pattern(aliases)
    own_stock = _OWN_STOCK
    possessive = _source_possessive(source_name)
    if possessive:
        own_stock = rf"(?:{_OWN_STOCK}|{possessive})"
    flags = re.IGNORECASE

    # The reporter invests in the target ("we purchased shares of Prelude",
    # "the Company agreed to make a strategic equity investment in Nanya").
    if _SELF_INVESTS_RE.search(evidence) and re.search(
        rf"(?:investment in|shares of|stock of|interest in)\s+(?:[\w\-]+\s+){{0,2}}?{target}",
        evidence, flags,
    ):
        return False

    # 1. The target as subject owns the reporter's shares:
    #    "Scotiabank holds approximately 14.9% of our issued and outstanding common shares"
    #    "NVIDIA made a $2 billion investment in the Company"
    if re.search(rf"{target}.{{0,110}}?\b{_HOLD_VERB}\b.{{0,120}}?{own_stock}",
                 evidence, flags | re.DOTALL):
        return True

    # 2. Passive: "all shares of our common stock held by Berkshire Hathaway"
    if re.search(rf"{own_stock}.{{0,60}}?\b(?:held|owned|beneficially owned) by\s+"
                 rf"(?:[\w\-]+\s+){{0,3}}?{target}", evidence, flags | re.DOTALL):
        return True

    # 3. Issuance or sale to the target:
    #    "we sold ... shares of our common stock ... to X"
    #    "the issuance and sale of ... Series A Convertible Preferred Stock ... to NVIDIA"
    #    The shares sold must not be the target's own ("our ABI ordinary shares to ABI").
    source_aliases = _aliases(source_name)
    self_subject = r"\b(?:we|the Company)\b"
    if source_aliases:
        self_subject = rf"(?:{self_subject}|{_alias_pattern(source_aliases)})"
    for m in re.finditer(
        rf"\b(?P<verb>issued|issue|sold|issuance(?: and sale)? of|sale of)\b"
        rf"(?P<obj>.{{0,200}}?)\bto\s+(?:an affiliate of\s+|affiliates of\s+)?{target}",
        evidence, flags | re.DOTALL,
    ):
        obj = m.group("obj")
        if re.search(target, obj, flags):
            continue
        if re.search(own_stock, obj, flags):
            return True
        # Issuance without a possessive: "issuance of Common Stock to NVIDIA",
        # or the reporter as subject: "SLB issued ... shares of its common stock to Aker".
        if m.group("verb").lower().startswith("issu"):
            if re.search(r"\b(?:[A-Z][\w\-]* ){0,4}(?:Common|Preferred) Stock\b", obj):
                return True
            before = evidence[max(0, m.start() - 40):m.start()]
            if re.search(self_subject, before, flags) and re.search(
                r"\bits\s+(?:[\w\-]+\s+){0,3}?(?:stock|shares)\b", obj, flags
            ):
                return True

    # 4. Private placement: "a private placement with NVIDIA Corporation, pursuant
    #    to which we sold ..."
    if re.search(rf"private placement (?:with|to)\s+(?:an affiliate of\s+)?{target}",
                 evidence, flags) and re.search(
        rf"(?:we|the Company)\s+(?:\w+\s+){{0,2}}?(?:sold|issued)|{own_stock}",
        evidence, flags):
        return True

    # 5. The reporter as subject issues shares to the target, target before the shares:
    #    "we agreed to sell and issue to SK ecoplant 10,000,000 shares of Series A RCPS"
    if re.search(rf"{self_subject}\s+(?:[\w\-]+\s+){{0,4}}?(?:sell and issue|issue and sell|"
                 rf"issued|issue|sold|sell) to\s+{target}\s+[\d,.]+\s+(?:million\s+)?shares\b",
                 evidence, flags):
        return True
    # 6. The reporter names its own stock: "Occidental issued 100,000 shares of
    #    Occidental series A preferred stock ... to Berkshire Hathaway"
    if source_aliases:
        src = _alias_pattern(source_aliases)
        if re.search(rf"{src}\s+issued\s+[\d,.]+\s+(?:million\s+)?shares of {src}\s+"
                     rf"(?:[\w\-]+\s+){{0,3}}?(?:stock|shares)\b.{{0,200}}?\bto\s+{target}",
                     evidence, flags | re.DOTALL):
            return True

    return False


def classify_investment(row: dict[str, Any]) -> str:
    """Classify one investment row: "ok" | "portfolio" | "reversed" | "other".

    "other" = the evidence does not describe ownership at all (a subsidiary, a
    royalty or collaboration partner, a generic target such as "joint ventures").

    The row is a dict in Store.relationships() format. Other types always
    return "ok". An uncertain case is "ok" - the rule drops or reverses only
    when the evidence is unambiguous.
    """
    if row.get("type") != "investment":
        return OK
    evidence = _norm(row.get("evidence") or "")
    if not evidence:
        return OK
    target_name = row.get("target_name") or ""
    source_name = row.get("source_name") or ""

    if _is_reversed(evidence, target_name, source_name):
        return REVERSED

    if _is_portfolio(evidence, target_name):
        return PORTFOLIO
    if _is_other(row, evidence, target_name):
        return OTHER
    return OK


def _is_portfolio(evidence: str, target_name: str) -> bool:
    if _STAKE_RE.search(evidence):
        return False
    if _STRONG_RE.search(evidence) or _STRONG_CASE_RE.search(evidence):
        return True
    weak = list(_WEAK_RE.finditer(evidence))
    if not weak:
        return False
    aliases = _aliases(target_name)
    if not aliases:
        return False
    target = _alias_pattern(aliases)
    # Target named as a separate investment -> not a portfolio row.
    if re.search(rf"(?:investment|interest|stake|shares) in\s+(?:the\s+)?{target}",
                 evidence, re.IGNORECASE):
        return False
    for t in re.finditer(target, evidence, re.IGNORECASE):
        for w in weak:
            gap = w.start() - t.end() if t.end() <= w.start() else t.start() - w.end()
            if gap <= _WEAK_WINDOW:
                return True
    return False


# --- Not an ownership relationship at all ("other") ---------------------------
#
# In the financial reviewer's hand-labeled sample (data/gold/
# investment_otos_2026-10-13.csv) 70/150 rows did not describe ownership at all.
# Only clear-cut cases are recognized here; a sign of a genuine stake (_STAKE_RE
# or an equity/investment word) always overrides the suspicion.

# The target is a group, not a named company: "joint ventures", "the Fund", "AI Fund JVs"
_GENERIC_TARGET_RE = re.compile(
    r"^(?:the |other |certain |our |various |unconsolidated |strategic )?"
    r"(?:[\w\-]+ ){0,3}?"
    r"(?:joint ventures|ventures|jvs|funds|fund|investees?|noncontrolling interests"
    r"|partnerships|affiliates|entities|vies)$"
)
# Named funds ("Intuitive Ventures Fund I") are not generic:
# require a lowercase initial, a the/other prefix or the plural "JVs".
_GENERIC_CASE_RE = re.compile(r"^(?:[a-z]|Other )|JVs$")

# Contractual relationship without ownership: royalty, milestone payment, license, collaboration.
def _contract_re(target: str) -> re.Pattern[str]:
    return re.compile(
        rf"royalt(?:y|ies)(?: payments?)? (?:to|from) {target}"
        rf"|{target}.{{0,80}}?\breceived royalty"
        rf"|milestone payments? (?:\w+ ){{0,3}}?(?:to|from) {target}"
        rf"|{target} is eligible to receive (?:\w+ ){{0,4}}?milestone"
        rf"|(?:collaboration|license|licensing)(?: and \w+)? agreement with {target}"
        rf"|{target}.{{0,40}}? amended the terms of the original collaboration"
        rf"|collaboration with {target}"
        rf"|{target} has exclusive rights to commercialize",
        re.IGNORECASE | re.DOTALL,
    )

# The target is now wholly owned: the remaining stake was bought.
_BOUGHT_OUT_RE = re.compile(
    # "will acquire the remaining" is a future deal: the stake is still a minority.
    r"(?<!will )\b(?:acquired|acquire|acquisition of|buying out|bought out|buy out|"
    r"payment of [\w$.,\s]{0,30}? for) the remaining\b"
    r"|\bin which [\w\s.,&]{0,40}? owns? a majority interest\b",
    re.IGNORECASE,
)

# Any equity/investment word blocks the contract rule.
_EQUITY_WORD_RE = re.compile(
    r"\b(?:equity|shares?|stock|stake|invest\w*|ownership|owns?|owned)\b",
    re.IGNORECASE,
)


def _is_other(row: dict[str, Any], evidence: str, target_name: str) -> bool:
    section = (row.get("section") or "").lower()
    # Exhibit 21 lists subsidiaries. A row without a percentage is a subsidiary;
    # one with a percentage ("STARS Alliance, LLC (25% interest)") may be a genuine
    # minority stake, so it is left as is.
    if section.startswith("exhibit21") and "%" not in evidence:
        return True
    name = _norm(target_name).strip()
    key = re.sub(r"[^a-z0-9\- ]+", " ", name.lower())
    key = re.sub(r"\s+", " ", key).strip()
    if key and _GENERIC_TARGET_RE.match(key) and _GENERIC_CASE_RE.search(name):
        return True
    if _BOUGHT_OUT_RE.search(evidence):
        return True
    if _STAKE_RE.search(evidence) or _EQUITY_WORD_RE.search(evidence):
        return False
    aliases = _aliases(target_name)
    if aliases and _contract_re(_alias_pattern(aliases)).search(evidence):
        return True
    return False


def _reverse(row: dict[str, Any]) -> dict[str, Any]:
    """A reversed row is shown as type owner (rationale at the top of the module)."""
    fixed = dict(row)
    fixed["type"] = "owner"
    fixed["reviewed"] = REVERSED
    return fixed


# The classification depends only on the row's texts, and the rules build
# expressions row by row (~1 ms/row, 3,700 rows = 4 s). The result is cached,
# so only the first page load in the process's lifetime pays for it.
_VERDICTS: dict[tuple, str] = {}


def _cached_verdict(row: dict[str, Any]) -> str:
    key = (row.get("rel_id"), row.get("evidence"), row.get("source_name"), row.get("target_name"))
    verdict = _VERDICTS.get(key)
    if verdict is None:
        verdict = _VERDICTS[key] = classify_investment(row)
    return verdict


def review_relationships(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop portfolio and non-ownership rows, turn reversed ones into owner rows.

    rel_id is preserved. Other types pass through unchanged.
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        if row.get("type") != "investment":
            out.append(row)
            continue
        verdict = _cached_verdict(row)
        if verdict in (PORTFOLIO, OTHER):
            continue
        out.append(_reverse(row) if verdict == REVERSED else row)
    return out
