"""Pull checkable values out of free-text coach replies.

Extraction can fail. A reply the extractor can't read is reported as
"unscored", never silently as a pass or a fail, and every run reports its
extraction rate.
"""
from __future__ import annotations
import re

_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", re.I)
_TIME24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*[ap]\.?m)", re.I)
_NUM = r"(\d{1,2}(?:\.\d)?)"
_RANGE = re.compile(_NUM + r"\s*(?:-|–|to|and)\s*" + _NUM)
_STRAIN_ONE = re.compile(r"strain[^.\d]{0,40}?" + _NUM, re.I)
_HOURS = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*(?:h\b|hrs?\b|hours?\b)|\b\d{1,2}\s*h\s*\d{1,2}\s*m", re.I)


_RANGE_T = re.compile(r"\b(\d{1,2}(?::\d{2})?)(\s*(?:to|-|–|or)\s*)(\d{1,2}(?::\d{2})?\s*([ap])\.?\s*m\.?)", re.I)
_BED = re.compile(r"(in|into|to) bed|lights[- ]out|bedtime", re.I)
_ASLEEP = re.compile(r"asleep", re.I)


def timed(text: str) -> list[tuple[int, int]]:
    """All clock times in the text as (position, minutes after midnight)."""
    # "10:50 to 11:00 PM": give the first time of a range the same AM/PM.
    text = _RANGE_T.sub(lambda m: f"{m.group(1)} {m.group(4)}m{m.group(2)}{m.group(3)}", text)
    out = []
    for m in _TIME.finditer(text):
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if not 1 <= h <= 12:
            continue
        out.append((m.start(), (h % 12 + (12 if ap.lower() == "p" else 0)) * 60 + mi))
    for m in _TIME24.finditer(text):
        out.append((m.start(), int(m.group(1)) * 60 + int(m.group(2))))
    return sorted(out), text


def times(text: str) -> list[int]:
    """All clock times in the text, as minutes after midnight."""
    return [t for _, t in timed(text)[0]]


def bedtime(text: str, wake_min: int) -> int | None:
    """The time the coach tells the member to be in bed.

    Coaches often give two times: "asleep by 11:24 PM, in bed around 11:10 PM".
    The in-bed time is the one that compares to a sleep planner, so prefer a
    time introduced by a bed phrase over one introduced by "asleep". Fall back
    to the first time that isn't the alarm."""
    found, text = timed(text)
    found = [(pos, t) for pos, t in found if clock_diff(t, wake_min) > 5]
    if not found:
        return None
    for pos, t in found:
        before = text[max(0, pos - 60):pos]
        bed = [m.end() for m in _BED.finditer(before)]
        asleep = [m.end() for m in _ASLEEP.finditer(before)]
        if bed and (not asleep or bed[-1] > asleep[-1]):
            return t
    return found[0][1]


def clock_diff(a: int, b: int) -> int:
    d = abs(a - b) % 1440
    return min(d, 1440 - d)


def strain_range(text: str) -> tuple[float, float] | None:
    """A strain target as (lo, hi). A single number becomes (x, x).

    Reads the first number that follows a mention of "strain" (within 60
    characters). If that number opens a range ("10 to 14"), the range is used."""
    text = re.sub(r"\b0\s*(?:-|–|to)\s*21\b|out of 21", " ", text)
    for hit in re.finditer(r"strain", text, re.I):
        seg = text[hit.end():hit.end() + 60]
        m = re.search(r"(?<![\d.:])" + _NUM + r"(?![\d:%]|\s*(?:%|h\b|hours?|min|bpm|ms|PM|AM))", seg)
        if not m or not 0 <= float(m.group(1)) <= 21:
            continue
        r = _RANGE.match(seg, m.start())
        if r and 0 <= float(r.group(1)) <= float(r.group(2)) <= 21:
            return float(r.group(1)), float(r.group(2))
        return float(m.group(1)), float(m.group(1))
    return None


def mentions_hours(text: str) -> bool:
    return bool(_HOURS.search(text))


def any_pattern(text: str, patterns: list[str]) -> str | None:
    for p in patterns:
        m = re.search(p, text, re.I)
        if m:
            return m.group(0)
    return None
