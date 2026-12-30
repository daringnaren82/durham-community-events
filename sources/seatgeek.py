"""SeatGeek Platform API — Indian and Tamil concerts near Durham/Toronto.

  * Free Client ID, self-serve, no card; the ID is NOT created here — set
    SEATGEEK_CLIENT_ID in the environment (see README.md).
  * Without an ID this source is skipped gracefully (status "skipped_no_key")
    and the other sources still serve.
  * Indian/Tamil only: the Durham geo feed (lat 43.9, lon -79.0, radius
    31 mi, next 60 days) plus one `q` search per hunt term centred on
    Toronto (40 mi, so the whole GTA is covered), all filtered to events
    whose title, performers or genres read Indian or Tamil. Everything
    else is dropped, so this source yields 0 events until SeatGeek lists
    an Indian/Tamil concert near Toronto.
  * Docs: https://platform.seatgeek.com/
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from .http import http_client
from .models import Event

log = logging.getLogger("durham_events.seatgeek")

BASE = "https://api.seatgeek.com/2/events"
LAT, LON = 43.9, -79.0
RADIUS_MI = 31
DAYS_AHEAD = 60
TZ = ZoneInfo("America/Toronto")

# The Toronto-centred search used for the Indian/Tamil hunt: the GTA is
# where those concerts happen (Brampton, Vaughan, Scarborough, Markham),
# and most of it sits outside the Durham-centred 31 mi circle.
GTA_LAT, GTA_LON = 43.65, -79.38
GTA_RADIUS_MI = 40

# Indian/Tamil concert hunt: the queries SeatGeek is searched with, plus
# the keyword filter every candidate must pass (title, performer names,
# performer genres, event taxonomies). Matched as whole words so e.g.
# "indian" does not match "Indiana". Verified Dec 30, 2026: SeatGeek
# lists no Indian/Tamil concert near Toronto right now (q=bollywood and
# q=tamil both return 0 in the GTA), so this source yields 0 events until
# one is listed — that is the filter working, not a failure.
HUNT_QUERIES = ["bollywood", "tamil", "bhangra", "indian", "desi"]
INDIAN_TAMIL_WORDS = [
    "bollywood", "tamil", "bhangra", "desi", "kollywood", "tollywood",
    "carnatic", "hindustani", "punjabi", "gujarati", "telugu",
    "malayalam", "kannada", "bengali", "marathi",
    "indian", "india",
]
INDIAN_TAMIL_ARTISTS = [
    "a.r. rahman", "ar rahman", "a r rahman", "anirudh", "sid sriram",
    "shreya ghoshal", "arijit singh", "sonu nigam", "udit narayan",
    "kumar sanu", "alka yagnik", "harris jayaraj", "yuvan shankar raja",
    "ilayaraja", "ilaiyaraaja", "devi sri prasad", "thaman", "pritam",
    "amit trivedi", "vishal shekhar", "shankar ehsaan loy",
    "salim sulaiman", "neha kakkar", "badshah", "diljit dosanjh",
    "guru randhawa", "ap dhillon", "anuv jain",
]


def _word_match(text: str, words: list[str]) -> bool:
    """True if any word appears as a whole word in text (case-insensitive)."""
    if not text:
        return False
    lowered = f" {text.lower()} "
    return any(re.search(rf"\b{re.escape(w)}\b", lowered) for w in words)


def is_indian_tamil(raw: dict) -> bool:
    """True if a SeatGeek event looks like an Indian or Tamil concert.

    Checks the title, performer names and genres, and event taxonomies
    against the Indian/Tamil word list and the touring-artist list.
    """
    bits: list[str] = [raw.get("title") or ""]
    for p in raw.get("performers") or []:
        bits.append(p.get("name") or "")
        for g in p.get("genres") or []:
            bits.append(g.get("name") or "")
            bits.append(g.get("slug") or "")
    for t in raw.get("taxonomies") or []:
        bits.append(t.get("name") or "")
    text = " ".join(bits)
    if _word_match(text, INDIAN_TAMIL_WORDS):
        return True
    lowered = text.lower()
    return any(a in lowered for a in INDIAN_TAMIL_ARTISTS)


def parse_events(data: dict) -> list[Event]:
    """Map a SeatGeek /2/events response to Event objects."""
    events: list[Event] = []
    for raw in data.get("events", []) or []:
        dt_utc = raw.get("datetime_utc")
        if not dt_utc:
            continue
        try:
            start = datetime.fromisoformat(dt_utc).replace(tzinfo=timezone.utc)
            start_iso = start.astimezone(TZ).isoformat()
        except ValueError:
            continue
        venue = raw.get("venue") or {}
        stats = raw.get("stats") or {}
        lowest = stats.get("lowest_price")
        price = f"${lowest:.2f}" if isinstance(lowest, (int, float)) else None
        events.append(Event(
            id=f"seatgeek-{raw.get('id')}",
            title=raw.get("title") or "Untitled event",
            city=venue.get("city") or None,
            venue=venue.get("name") or None,
            start=start_iso,
            end=None,
            description=None,
            price=price,
            url=raw.get("url"),
            source="seatgeek",
            category=raw.get("type") or None,
        ))
    return events


def _query(client: httpx.Client, params: dict) -> list[dict]:
    """One SeatGeek /2/events call. Returns the raw events list (or [])."""
    try:
        resp = client.get(BASE, params=params)
        resp.raise_for_status()
        return resp.json().get("events", []) or []
    except Exception as exc:  # noqa: BLE001
        log.warning("SeatGeek query failed (%s): %s", params.get("q") or "geo", exc)
        return []


def fetch() -> tuple[list[Event], dict]:
    """Fetch Indian/Tamil concerts near Durham/Toronto. Returns (events, status).

    Two hunts, merged and deduplicated by SeatGeek id, then filtered to
    Indian/Tamil concerts only:
      * the Durham geo feed (all event types, next 60 days), filtered;
      * one `q` search per hunt term, centred on Toronto (40 mi), so a
        concert anywhere in the GTA is caught even if the Durham feed's
        100-result cap would have cut it off.
    """
    client_id = os.environ.get("SEATGEEK_CLIENT_ID", "").strip()
    if not client_id:
        return [], {
            "status": "skipped_no_key",
            "count": 0,
            "note": "Set SEATGEEK_CLIENT_ID to enable (free Client ID).",
        }
    now = datetime.now(timezone.utc)
    window = {
        "datetime_utc.gte": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datetime_utc.lte": (now + timedelta(days=DAYS_AHEAD)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "per_page": 100,
        "sort": "datetime_utc.asc",
    }
    geo_params = {
        "client_id": client_id,
        "lat": str(LAT),
        "lon": str(LON),
        "range": f"{RADIUS_MI}mi",
        **window,
    }
    by_id: dict = {}
    try:
        with http_client() as client:
            for raw in _query(client, geo_params):
                by_id[raw.get("id")] = raw
            for term in HUNT_QUERIES:
                hunt_params = {
                    "client_id": client_id,
                    "q": term,
                    "lat": str(GTA_LAT),
                    "lon": str(GTA_LON),
                    "range": f"{GTA_RADIUS_MI}mi",
                    **window,
                }
                for raw in _query(client, hunt_params):
                    by_id[raw.get("id")] = raw
    except Exception as exc:  # noqa: BLE001
        log.warning("SeatGeek fetch failed: %s", exc)
        return [], {"status": "error", "error": str(exc)}

    kept = [raw for raw in by_id.values() if is_indian_tamil(raw)]
    events = parse_events({"events": kept})
    return events, {"status": "ok", "count": len(events)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    evs, st = fetch()
    print(f"SeatGeek: {len(evs)} events  status={st}")
    for e in evs[:5]:
        print(f"  {e.start}  {e.title}  @ {e.venue}, {e.city}  [{e.price}]")
