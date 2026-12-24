"""Customer concentration from 10-K text with regular expressions.

Most companies do not name their largest customers, but they state the share:
"one customer accounted for 24% of net revenue". LLM extraction does not
store this, because the edge has no target. The sentence is, however, so
formulaic that a regular expression captures it reliably.

Two pitfalls:
- the same sentence structure often gives a receivables share ("15% of accounts
  receivable"); only those referring to revenue are accepted
- "no customer accounted for more than 10%" is also information: there is no concentration.
"""

from __future__ import annotations

import re
from typing import Any

_NUM_WORDS = r"one|two|three|four|five|six|seven|eight|nine|ten"
_WHO = (
    rf"(?P<who>\b(?:(?:our|the)\s+)?(?:(?:{_NUM_WORDS}|\d+|a single|single|another|largest|"
    rf"(?:{_NUM_WORDS}|\d+)\s+largest)\s+)?"
    # At most two qualifiers in between: "one direct customer", "two OEM customers".
    r"(?:(?!(?:and|or|to|of|by|from|had|have|has|with|that|which|were|was|is|are|in|on|for)\b)[\w-]+\s+){0,2}?"
    r"(?:customers?|clients?|distributors?|wholesalers?|retailers?)"
    # A letter id only in upper case and as its own word: "customers each" is not Customer E.
    r"(?-i:\s+[A-H]\b)?)"
)
_VERB = r"(?:accounted|represented|comprised|constituted|made\s+up)\s+(?:for\s+)?"
_QUAL = r"(?:approximately|about|roughly|nearly|over|more\s+than|less\s+than|in\s+excess\s+of|an\s+aggregate\s+of|a\s+total\s+of)?\s*"
_PCT = r"(?P<pct>\d{1,3}(?:\.\d+)?)\s*(?:%|percent)"
# The tail is a lookahead that does not consume text: otherwise "Customer A ... 12% and
# Customer B ... 11% of revenue" would only find A.
_OF = r"(?=(?P<tail>[^.;]{0,90}))"

PATTERN = re.compile(_WHO + r"(?P<gap>[^.;]{0,140}?)" + _VERB + _QUAL + _PCT + _OF, re.IGNORECASE)
NONE_PATTERN = re.compile(
    r"\b(?:no|none\s+of\s+our)\s+(?:[\w-]+\s+){0,3}?(?:or\s+)?(?:customer|client)s?[^.;]{0,80}?"
    r"(?:accounted|represented)\s+(?:for\s+)?(?:more\s+than\s+|over\s+|in\s+excess\s+of\s+)?"
    r"(?P<pct>\d{1,2})\s*(?:%|percent)" + _OF,
    re.IGNORECASE,
)
REVENUE = re.compile(r"\b(?:revenues?|sales|net\s+sales|net\s+revenues?|turnover)\b", re.IGNORECASE)
NOT_REVENUE = re.compile(
    r"receivables?|accounts\s+receivable|purchases|inventory|backlog|cost\s+of|payables?|deposits|loans",
    re.IGNORECASE,
)
# A geographic split ("customers headquartered outside the U.S. accounted for 31%")
# is not customer concentration.
GEOGRAPHY = re.compile(
    r"headquartered|located|outside|domestic|international|foreign|united\s+states|u\.s\.|"
    r"region|countr|americas|europe|asia|china|japan",
    re.IGNORECASE,
)
# A single customer: singular form preceded by one/single/another/other/largest
# ("one direct customer", "the other end customer"). The plural ("our five largest
# customers") is always a group.
_SINGLE = re.compile(
    r"\b(?:one|a\s+single|single|another|other|largest)\b(?:\s+[\w-]+){0,2}?\s+"
    r"(?:customer|client|distributor|wholesaler|retailer)$"
    r"|(?:customer|client)\s+(?-i:[A-H])$",
    re.IGNORECASE,
)


def _is_revenue(tail: str) -> bool:
    # What decides is what the share refers to: the first recognizable word.
    rev, other = REVENUE.search(tail), NOT_REVENUE.search(tail)
    if rev is None:
        return False
    return other is None or rev.start() < other.start()


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start))
    right_candidates = [i for i in (text.find(". ", end), text.find("\n", end)) if i != -1]
    right = min(right_candidates) if right_candidates else len(text)
    return " ".join(text[left + 1:right + 1].split())[:400]


def find_disclosures(text: str) -> list[dict[str, Any]]:
    """All revenue shares in the text.

    Returns: who (description), pct, single (one customer), none (no concentration
    above pct), evidence (sentence).
    """
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, float]] = set()
    for match in NONE_PATTERN.finditer(text):
        if not _is_revenue(match.group("tail")):
            continue
        pct = float(match.group("pct"))
        key = ("none", pct)
        if key in seen:
            continue
        seen.add(key)
        out.append({"who": "no single customer", "pct": pct, "single": False, "none": True,
                    "evidence": _sentence(text, match.start(), match.end())})
    for match in PATTERN.finditer(text):
        pct = float(match.group("pct"))
        if not 0 < pct <= 100 or not _is_revenue(match.group("tail")):
            continue
        who = " ".join(match.group("who").split())
        who = re.sub(r"^s\s+", "", who)  # "Hormel's largest customer": the apostrophe splits the word
        # "No single customer ..." / "No bottlers or customers ...": handled
        # by NONE_PATTERN. The negation can be a few words away.
        # The negation can be far: "No customer or single group of customers
        # under common control accounted for 10%". Check from the start of the sentence.
        sentence_start = max(text.rfind(". ", 0, match.start()), text.rfind("\n", 0, match.start()), 0)
        before = text[sentence_start:match.start()]
        if re.search(r"\b(?:no|none\s+of)\b[^.;]*$", before, re.IGNORECASE) or \
                re.match(r"^(?:no|none)\b", who, re.IGNORECASE):
            continue
        if GEOGRAPHY.search(match.group("gap")) or GEOGRAPHY.search(who):
            continue
        sentence = _sentence(text, match.start(), match.end())
        key = (sentence, pct)
        if key in seen:
            continue
        seen.add(key)
        out.append({"who": who, "pct": pct, "single": bool(_SINGLE.search(who)), "none": False,
                    "evidence": sentence})
    return out


_YEAR = re.compile(r"\b(20\d\d)\b")


def period_year(evidence: str) -> int | None:
    """The first year in the sentence, e.g. 'In fiscal year 2024, one customer...' -> 2024.

    A filing often also gives previous years' shares; an older year
    must not be shown as the current situation (LRCX: 17% was the FY2024 figure).
    """
    match = _YEAR.search(evidence or "")
    return int(match.group(1)) if match else None


def summarize(disclosures: list[dict[str, Any]]) -> dict[str, Any]:
    """Filing summary: the largest single-customer share and whether there is 'no concentration'."""
    singles = [d["pct"] for d in disclosures if d["single"]]
    groups = [d["pct"] for d in disclosures if not d["single"] and not d["none"]]
    none = [d["pct"] for d in disclosures if d["none"]]
    return {
        "max_single_pct": max(singles) if singles else None,
        "max_group_pct": max(groups) if groups else None,
        "none_above_pct": min(none) if none else None,
        "count": len(disclosures),
    }
