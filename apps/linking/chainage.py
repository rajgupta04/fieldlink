"""Pure-Python chainage parsing and spatial overlap utilities.

Canonical representation is integer metres (e.g. "2+400" -> 2400).
"""

from __future__ import annotations

import re

# Matches "2+400", "ch 2+400", "CH2+500", "0+050"
_PLUS_CHAINAGE_RE = re.compile(
    r"\b(?:ch\.?\s*)?(\d{1,2})\s*\+\s*(\d{3})\b",
    re.IGNORECASE,
)

# Matches "km 2.4", "km 1.25", "KM2.4"
_KM_CHAINAGE_RE = re.compile(
    r"\bkm\.?\s*(\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)

# Matches "CH 2400", "ch. 2400", "ch 850" (must have explicit CH prefix)
_CH_METRES_RE = re.compile(
    r"\bch\.?\s*(\d{3,5})\b",
    re.IGNORECASE,
)

# Range connector between two chainage expressions
_RANGE_RE = re.compile(
    r"(?:from\s+|between\s+)?(?P<a>(?:ch\.?\s*)?\d{1,2}\s*\+\s*\d{3}|km\.?\s*\d+(?:\.\d+)?|ch\.?\s*\d{3,5})"
    r"\s*(?:to|and|-|–|—)\s*"
    r"(?P<b>(?:ch\.?\s*)?\d{1,2}\s*\+\s*\d{3}|km\.?\s*\d+(?:\.\d+)?|ch\.?\s*\d{3,5})",
    re.IGNORECASE,
)


def parse_chainage(token: str) -> int | None:
    """Parse a single chainage expression into integer metres.

    Supported formats:
        - "2+400", "CH 2+400", "ch2+500" -> 2400, 2500
        - "km 2.4", "KM 1.5" -> 2400, 1500
        - "CH 2400", "ch. 850" -> 2400, 850
    """
    if not token or not isinstance(token, str):
        return None
    s = token.strip()

    m = _PLUS_CHAINAGE_RE.search(s)
    if m:
        km = int(m.group(1))
        metres = int(m.group(2))
        return km * 1000 + metres

    m = _KM_CHAINAGE_RE.search(s)
    if m:
        return int(round(float(m.group(1)) * 1000))

    m = _CH_METRES_RE.search(s)
    if m:
        return int(m.group(1))

    return None


def extract_chainage_range(text: str) -> tuple[int | None, int | None]:
    """Extract (chainage_from_m, chainage_to_m) from free-form field text.

    Returns (None, None) when no chainage expression is present.
    For a single point chainage (e.g. "near ch 2+400"), returns (2400, 2400).
    """
    if not text or not isinstance(text, str):
        return None, None

    range_match = _RANGE_RE.search(text)
    if range_match:
        a = parse_chainage(range_match.group("a"))
        b = parse_chainage(range_match.group("b"))
        if a is not None and b is not None:
            return (min(a, b), max(a, b))

    # Collect all individual chainage mentions in order of precedence
    points: list[int] = []
    for regex in (_PLUS_CHAINAGE_RE, _KM_CHAINAGE_RE, _CH_METRES_RE):
        for match in regex.finditer(text):
            val = parse_chainage(match.group(0))
            if val is not None and val not in points:
                points.append(val)

    if not points:
        return None, None
    if len(points) == 1:
        return points[0], points[0]
    return min(points[0], points[1]), max(points[0], points[1])


def format_chainage(metres: int | None) -> str:
    """Format integer metres into standard k+mmm notation (e.g. 2400 -> '2+400')."""
    if metres is None:
        return "-"
    km = metres // 1000
    rem = metres % 1000
    return f"{km}+{rem:03d}"


def chainage_overlap_score(
    entry_from: int | None,
    entry_to: int | None,
    act_start: int | None,
    act_end: int | None,
) -> float:
    """Compute a 0.0-1.0 spatial overlap score between entry and activity chainages.

    - If entry has no chainage, returns 0.5 (neutral; do not penalise missing chainage).
    - If entry has chainage but activity has no chainage (project-wide), returns 0.3.
    - If entry is a point inside [act_start, act_end], returns 1.0.
    - If entry is a range overlapping [act_start, act_end], returns fraction of entry
      range covered by the activity range.
    - If disjoint, decays smoothly within 300 m tolerance, else 0.0.
    """
    if entry_from is None:
        return 0.5
    if entry_to is None:
        entry_to = entry_from
    if entry_from > entry_to:
        entry_from, entry_to = entry_to, entry_from

    if act_start is None or act_end is None:
        return 0.3

    # Point chainage check
    if entry_from == entry_to:
        if act_start <= entry_from <= act_end:
            return 1.0
        dist = min(abs(entry_from - act_start), abs(entry_from - act_end))
        if dist <= 250:
            return round(max(0.0, 0.5 * (1.0 - dist / 250.0)), 4)
        return 0.0

    # Interval overlap
    overlap = max(0, min(entry_to, act_end) - max(entry_from, act_start))
    if overlap > 0:
        span = max(1, entry_to - entry_from)
        return round(min(1.0, overlap / span), 4)

    dist = max(act_start - entry_to, entry_from - act_end)
    if dist <= 250:
        return round(max(0.0, 0.4 * (1.0 - dist / 250.0)), 4)
    return 0.0
