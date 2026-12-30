"""SeatGeek Platform API — concerts and other events near Durham Region.

  * Free Client ID, self-serve, no card; the ID is NOT created here — set
    SEATGEEK_CLIENT_ID in the environment (see README.md).
  * Without an ID this source is skipped gracefully (status "skipped_no_key")
    and the other sources still serve.
  * Query: one geo search around Durham Region (lat 43.9, lon -79.0,
    radius 31 mi covers Whitby, Ajax, Pickering, Oshawa and Clarington),
    next 60 days, up to 100 results, sorted by date.
  * Docs: https://platform.seatgeek.com/
"""

from __future__ import annotations

import logging
import os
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


def fetch() -> tuple[list[Event], dict]:
    """Fetch SeatGeek events near Durham. Returns (events, status)."""
    client_id = os.environ.get("SEATGEEK_CLIENT_ID", "").strip()
    if not client_id:
        return [], {
            "status": "skipped_no_key",
            "count": 0,
            "note": "Set SEATGEEK_CLIENT_ID to enable (free Client ID).",
        }
    now = datetime.now(timezone.utc)
    params = {
        "client_id": client_id,
        "lat": str(LAT),
        "lon": str(LON),
        "range": f"{RADIUS_MI}mi",
        "datetime_utc.gte": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datetime_utc.lte": (now + timedelta(days=DAYS_AHEAD)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "per_page": 100,
        "sort": "datetime_utc.asc",
    }
    try:
        with http_client() as client:
            resp = client.get(BASE, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("SeatGeek fetch failed: %s", exc)
        return [], {"status": "error", "error": str(exc)}

    events = parse_events(data)
    return events, {"status": "ok", "count": len(events)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    evs, st = fetch()
    print(f"SeatGeek: {len(evs)} events  status={st}")
    for e in evs[:5]:
        print(f"  {e.start}  {e.title}  @ {e.venue}, {e.city}  [{e.price}]")
