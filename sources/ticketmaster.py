"""Ticketmaster Discovery API — the one city-filtered events API with a free tier.

  * Free key, self-serve, no card; 5,000 calls/day. The key is NOT created
    here — set TICKETMASTER_API_KEY in the environment (see README.md).
  * Without a key this source is skipped gracefully (status "skipped_no_key")
    and the other sources still serve.
  * Query: one geo search around Durham Region (lat 43.9, lon -79.0,
    radius 50 km covers Whitby, Ajax, Pickering, Oshawa and Clarington),
    next 60 days, up to 100 results, sorted by date.
  * Docs: https://developer.ticketmaster.com/products-and-docs/apis/discovery-api/v2/
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from .http import http_client
from .models import Event

log = logging.getLogger("durham_events.ticketmaster")

BASE = "https://app.ticketmaster.com/discovery/v2/events.json"
LAT, LON = 43.9, -79.0
RADIUS_KM = 50
DAYS_AHEAD = 60
TZ = ZoneInfo("America/Toronto")


def fetch() -> tuple[list[Event], dict]:
    """Fetch Ticketmaster events near Durham. Returns (events, status)."""
    key = os.environ.get("TICKETMASTER_API_KEY", "").strip()
    if not key:
        return [], {
            "status": "skipped_no_key",
            "count": 0,
            "note": "Set TICKETMASTER_API_KEY to enable (free key, 5,000 calls/day).",
        }
    now = datetime.now(TZ)
    params = {
        "apikey": key,
        "latlong": f"{LAT},{LON}",
        "radius": str(RADIUS_KM),
        "unit": "km",
        "startDateTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endDateTime": (now + timedelta(days=DAYS_AHEAD)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "size": 100,
        "sort": "date,asc",
    }
    try:
        with http_client() as client:
            resp = client.get(BASE, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("Ticketmaster fetch failed: %s", exc)
        return [], {"status": "error", "error": str(exc)}

    raw_events = (data.get("_embedded") or {}).get("events", [])
    events: list[Event] = []
    for raw in raw_events:
        dates = raw.get("dates", {}).get("start", {})
        local_date = dates.get("localDate")
        if not local_date:
            continue
        local_time = dates.get("localTime") or "00:00:00"
        tz_name = dates.get("timezone") or "America/Toronto"
        try:
            from dateutil import parser as date_parser
            start = date_parser.parse(f"{local_date} {local_time}").replace(tzinfo=ZoneInfo(tz_name))
            start_iso = start.isoformat()
        except Exception:  # noqa: BLE001
            start_iso = None
        venues = (raw.get("_embedded") or {}).get("venues", [])
        venue = venues[0] if venues else {}
        city = ((venue.get("city") or {}).get("name")) or None
        venue_name = venue.get("name")
        prices = raw.get("priceRanges") or []
        price = None
        if prices:
            p = prices[0]
            cur = p.get("currency", "")
            if p.get("min") is not None and p.get("max") is not None:
                price = f"${p['min']:.2f} – ${p['max']:.2f} {cur}".strip()
            elif p.get("min") is not None:
                price = f"from ${p['min']:.2f} {cur}".strip()
        classifications = raw.get("classifications") or []
        category = None
        if classifications:
            seg = (classifications[0].get("segment") or {}).get("name")
            gen = (classifications[0].get("genre") or {}).get("name")
            category = gen if gen and gen != "Undefined" else seg
        events.append(Event(
            id=f"ticketmaster-{raw.get('id')}",
            title=raw.get("name") or "Untitled event",
            city=city,
            venue=venue_name,
            start=start_iso,
            end=None,
            description=None,
            price=price,
            url=raw.get("url"),
            source="ticketmaster",
            category=category,
        ))
    return events, {"status": "ok", "count": len(events)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    evs, st = fetch()
    print(f"Ticketmaster: {len(evs)} events  status={st}")
    for e in evs[:5]:
        print(f"  {e.start}  {e.title}  @ {e.venue}, {e.city}  [{e.price}]")
