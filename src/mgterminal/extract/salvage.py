"""Salvaging a truncated JSON response.

A small local model sometimes gets stuck in a repetition loop and generates the
same row until it hits the context or token limit. The response is then
truncated: '{"relationships": [{...}, {...}, {"source": "NVIDIA CORP",'

The complete objects at the start are still usable, so they are kept
instead of discarding the whole chunk.
"""

from __future__ import annotations

import json
import logging
from typing import Any

log = logging.getLogger(__name__)


def _complete_objects(text: str, start: int) -> list[dict[str, Any]]:
    """Read consecutive fully closed {...} objects from the given position."""
    objects: list[dict[str, Any]] = []
    depth = 0
    in_string = False
    escaped = False
    obj_start = -1

    for i in range(start, len(text)):
        ch = text[i]

        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                obj_start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and obj_start >= 0:
                try:
                    objects.append(json.loads(text[obj_start : i + 1]))
                except json.JSONDecodeError:
                    pass
                obj_start = -1
            elif depth < 0:
                break
        elif ch == "]" and depth == 0:
            break

    return objects


def salvage_relationships(text: str) -> list[dict[str, Any]]:
    """Extract the complete relationship objects from a truncated response.

    Returns an empty list if nothing usable is found.
    """
    if not text:
        return []

    # Complete response: normal parsing is enough.
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        pass
    else:
        if isinstance(parsed, dict):
            rows = parsed.get("relationships", [])
            return rows if isinstance(rows, list) else []
        return parsed if isinstance(parsed, list) else []

    marker = text.find('"relationships"')
    if marker < 0:
        # Maybe a bare list.
        bracket = text.find("[")
        if bracket < 0:
            return []
        start = bracket + 1
    else:
        bracket = text.find("[", marker)
        if bracket < 0:
            return []
        start = bracket + 1

    salvaged = _complete_objects(text, start)
    if salvaged:
        log.warning(
            "response was truncated, salvaged %s complete rows", len(salvaged)
        )
    return salvaged
