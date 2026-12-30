"""Shared event model and helpers for the Durham Community events backend."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Optional

# All source times are local to Durham Region.
LOCAL_TZ = "America/Toronto"


@dataclass
class Event:
    id: str
    title: str
    city: Optional[str] = None
    venue: Optional[str] = None
    start: Optional[str] = None  # ISO 8601 with offset, e.g. 2027-01-09T11:00:00-05:00
    end: Optional[str] = None
    description: Optional[str] = None
    price: Optional[str] = None  # human string, e.g. "$10.00" or "Free"; None = unknown
    url: Optional[str] = None
    source: str = ""
    category: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


def slug(text: str, length: int = 40) -> str:
    """URL-safe slug, truncated."""
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:length] or "event"


def stable_id(source: str, *parts: str) -> str:
    """Short deterministic id from source + key parts."""
    raw = "|".join(parts)
    return f"{source}-{hashlib.sha1(raw.encode()).hexdigest()[:12]}"


def clean_text(html_or_text: Optional[str], limit: int = 500) -> Optional[str]:
    """Strip HTML tags/entities from a snippet and collapse whitespace."""
    if not html_or_text:
        return None
    import html as html_mod
    from bs4 import BeautifulSoup

    text = BeautifulSoup(html_mod.unescape(html_or_text), "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text or None


def parse_local(dt_date: str, time_str: Optional[str]) -> Optional[str]:
    """Combine a YYYY-MM-DD date and an HH:MM:SS (or h:mm am/pm) time into
    an ISO 8601 string in America/Toronto. Returns None on failure."""
    from dateutil import parser as date_parser
    from zoneinfo import ZoneInfo

    try:
        if time_str:
            dt = date_parser.parse(f"{dt_date} {time_str}")
        else:
            dt = date_parser.parse(dt_date)
    except (ValueError, OverflowError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(LOCAL_TZ))
    return dt.isoformat()


def dedupe(events: list[Event]) -> list[Event]:
    """Remove duplicates by (title, start, venue), case-insensitive.
    First occurrence wins (sources are merged in priority order)."""
    seen: set[tuple[str, Optional[str], Optional[str]]] = set()
    out: list[Event] = []
    for e in events:
        key = (e.title.strip().lower(), e.start, (e.venue or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out
