"""Parsing Exhibit 21 without a language model.

Exhibit 21 is a table, not prose: every row has the form
"Name | Jurisdiction |". Running it through a language model is slow,
incomplete and unnecessary:

  * Comcast's list took 33 minutes and hit the token limit 19 times.
  * The limit means the tail of long lists was never extracted.
  * A model can misspell a name; a rule-based parser cannot.

With rule-based parsing the same work takes milliseconds and the result is
complete. The language model remains the fallback for exhibits that
are not in table form.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Header rows and other framing that is not a subsidiary.
HEADER_WORDS = (
    "jurisdiction", "incorporation", "organization", "name of subsidiar",
    "subsidiaries of", "subsidiary", "state or other", "exhibit", "document",
    "list of", "percentage", "ownership", "country",
)

# A name must contain letters; bare numbers and punctuation are framing.
HAS_LETTERS = re.compile(r"[A-Za-z]{2}")

MIN_NAME = 3
MAX_NAME = 120
MAX_JURISDICTION = 60


@dataclass(frozen=True)
class Subsidiary:
    """One row of the subsidiary list."""

    name: str
    jurisdiction: str
    line: str

    @property
    def evidence(self) -> str:
        """The row as such is the evidence: it appears verbatim in the exhibit."""
        return self.line


def _looks_like_header(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in HEADER_WORDS)


def _cells(line: str) -> list[str]:
    """Table cells. html_to_text separates them with a vertical bar."""
    return [cell.strip() for cell in line.split("|") if cell.strip()]


def _merge_wrapped(lines: list[str]) -> list[str]:
    """Join a wrapped table cell to the next row.

    Some exhibits wrap a cell so that the name and the jurisdiction are
    on different rows:

        Apple Services Pte. Ltd.
        | Singapore

    Without joining, neither row qualifies: the first has no
    jurisdiction, the second no name.
    """
    merged: list[str] = []
    index = 0
    while index < len(lines):
        current = lines[index]
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if "|" not in current and following.lstrip().startswith("|"):
            merged.append(f"{current.strip()} {following.strip()}")
            index += 2
        else:
            merged.append(current)
            index += 1
    return merged


# "•CVS Foreign, Inc. (New York)" - name with the jurisdiction in parentheses.
PAREN_ROW = re.compile(r"^\W*(?P<name>[^()]{3,120}?)\s*\((?P<where>[^()]{2,40})\)\s*$")


def _clean_name(text: str) -> str:
    """Remove debris left by HTML around the name: '>NBBC, LLC'."""
    return re.sub(r"^[^\w(]+|[\s|]+$", "", text)


def _accept(name: str, jurisdiction: str) -> bool:
    if not (MIN_NAME <= len(name) <= MAX_NAME):
        return False
    if len(jurisdiction) > MAX_JURISDICTION:
        return False
    if not HAS_LETTERS.search(name):
        return False
    return not (_looks_like_header(name) or _looks_like_header(jurisdiction))


def _from_table(lines: list[str]) -> list[tuple[str, str, str]]:
    """The most common form: 'Name | Jurisdiction |' on one row."""
    found: list[tuple[str, str, str]] = []
    for raw in _merge_wrapped(lines):
        cells = _cells(raw)
        if len(cells) >= 2:
            found.append((_clean_name(cells[0]), cells[1], raw.strip()))
    return found


def _from_cell_stream(lines: list[str]) -> list[tuple[str, str, str]]:
    """A form where every cell is on its own row.

    Dominion Energy's exhibit looks like this: separator row, name, separator row,
    jurisdiction, separator row... The number of columns is read from the header row.
    """
    cells = [l.strip() for l in lines if l.strip() and l.strip() != "|"]

    start = next(
        (i for i, c in enumerate(cells) if c.lower().startswith("name")), None
    )
    if start is None:
        return []

    width = 0
    while start + width < len(cells) and (
        cells[start + width].lower().startswith("name")
        or _looks_like_header(cells[start + width])
    ):
        width += 1
    if not 2 <= width <= 6:
        return []

    body = cells[start + width :]
    found: list[tuple[str, str, str]] = []
    for index in range(0, len(body) - width + 1, width):
        row = body[index : index + width]
        found.append((_clean_name(row[0]), row[1], " | ".join(row)))
    return found


def _from_paren_list(lines: list[str]) -> list[tuple[str, str, str]]:
    """List form: '•CVS Foreign, Inc. (New York)'."""
    found: list[tuple[str, str, str]] = []
    for raw in lines:
        match = PAREN_ROW.match(raw.strip())
        if match:
            found.append(
                (_clean_name(match["name"]), match["where"].strip(), raw.strip())
            )
    return found


def _jurisdictions_look_sane(rows: list[tuple[str, str, str]]) -> bool:
    """Quality gate for the column split.

    If the split of cell rows goes askew, company names end up in place of
    jurisdictions. Then it is better to leave the exhibit to the language model than
    to store wrong data.
    """
    if len(rows) < 2:
        return True
    suffixes = ("llc", "inc", "inc.", "corp", "corporation", "ltd", "l.p.", "lp")
    bad = sum(
        1
        for _, where, _ in rows
        if len(where) > 45 or where.lower().rstrip(".,").endswith(suffixes)
    )
    return bad / len(rows) < 0.2


def parse_subsidiaries(text: str, *, parent_name: str = "") -> list[Subsidiary]:
    """Extract subsidiaries from Exhibit 21 without a language model.

    Three forms that cover most exhibits. The strategies
    are tried in order and the first valid one wins.
    Returns an empty list if the exhibit is free text - then
    the caller passes it to the language model.
    """
    lines = text.splitlines()
    parent = parent_name.strip().lower()

    # The table form is the most reliable, so a single row is enough. The cell-row
    # and list forms can accidentally match a single line of text,
    # so they require at least two.
    strategies = ((_from_table, 1), (_from_cell_stream, 2), (_from_paren_list, 2))

    for strategy, minimum in strategies:
        candidates = strategy(lines)
        accepted = [(n, w, l) for n, w, l in candidates if _accept(n, w)]
        if len(accepted) < minimum or not _jurisdictions_look_sane(accepted):
            continue

        seen: set[str] = set()
        rows: list[Subsidiary] = []
        for name, jurisdiction, line in accepted:
            key = name.lower()
            if key == parent or key in seen:
                continue
            seen.add(key)
            rows.append(Subsidiary(name=name, jurisdiction=jurisdiction, line=line))
        if rows:
            return rows

    return []
