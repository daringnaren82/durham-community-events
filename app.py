"""Durham Community — real-time events backend (v1).

Merges live events for Durham Region (Whitby, Ajax, Pickering, Oshawa,
Clarington) from three sources and serves them as one JSON feed for the
Android app:

  * libcal          — Whitby Public Library program feeds (RSS, keyless)
  * durham_calendar — Region of Durham month calendar (HTML, keyless)
  * ticketmaster    — Ticketmaster Discovery API (needs free API key)
  * seatgeek        — SeatGeek Platform API (needs free Client ID)

Plus a static Hindu festival calendar (37 festivals, 2027) at /api/festivals,
and the app's content listings (seed events, groups, directory) mirrored
from Models.kt as JSON at /api/seed-events, /api/groups, /api/directory.

Endpoints:
  GET  /                service info
  GET  /api/health      per-source status, last fetch, totals
  GET  /api/events      merged events (?city=&from=&to=)
  POST /api/refresh     refresh all sources now
  GET  /api/festivals   the 37 Hindu festivals for 2027
  GET  /api/seed-events the 32 verified seed events
  GET  /api/groups      the 31 verified joinable groups
  GET  /api/directory   the 49 verified directory listings

Refresh runs on a 6-hour schedule in the background, on startup, on the
first /api/events call when the cache is empty, and on POST /api/refresh.
If a source fails, the last good cached copy keeps serving.

Run:  uvicorn app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sources import durham, festivals, libcal, listings, seatgeek, ticketmaster
from sources.models import Event, dedupe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("durham_events")

TZ = ZoneInfo("America/Toronto")
REFRESH_INTERVAL_SECONDS = 6 * 60 * 60  # 6 hours

app = FastAPI(title="Durham Community Events", version="1.0.0")

# Public read-only data (community events, groups, directory): allow any
# website to read it, so the Durham Pulse website and other web front-ends
# can fetch the API straight from the browser. GET only.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

# In-memory cache: the last good merged list + per-source status.
_cache: dict = {
    "events": [],              # list[Event]
    "last_fetched": None,      # ISO timestamp or None
    "source_status": {},       # source -> status dict
    "refreshing": False,
}
_refresh_lock = asyncio.Lock()


def _today() -> date:
    return datetime.now(TZ).date()


def _parse_date_param(value: str | None, name: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid {name} date (use YYYY-MM-DD): {value!r}")


async def refresh_all() -> dict:
    """Fetch every source, merge, dedupe, sort, store. Never raises."""
    async with _refresh_lock:
        _cache["refreshing"] = True
        try:
            # Sources are synchronous HTTP; run them in threads so the
            # event loop stays responsive.
            libcal_events, libcal_status = await asyncio.to_thread(libcal.fetch)
            durham_events, durham_status = await asyncio.to_thread(durham.fetch)
            tm_events, tm_status = await asyncio.to_thread(ticketmaster.fetch)
            sg_events, sg_status = await asyncio.to_thread(seatgeek.fetch)

            merged = dedupe([*libcal_events, *durham_events, *tm_events, *sg_events])
            merged.sort(key=lambda e: (e.start or "9999", e.title.lower()))

            _cache["events"] = merged
            _cache["last_fetched"] = datetime.now(TZ).isoformat()
            _cache["source_status"] = {
                "libcal": libcal_status,
                "durham_calendar": durham_status,
                "ticketmaster": tm_status,
                "seatgeek": sg_status,
            }
            log.info("Refresh done: %d events (libcal=%d, durham=%d, ticketmaster=%d, seatgeek=%d)",
                     len(merged), len(libcal_events), len(durham_events), len(tm_events), len(sg_events))
        except Exception as exc:  # noqa: BLE001 - a failed refresh must not kill the service
            log.exception("Refresh failed: %s", exc)
            _cache["source_status"]["_refresh_error"] = str(exc)
        finally:
            _cache["refreshing"] = False
        return health_payload()


def health_payload() -> dict:
    fest = festivals.load()
    seed = listings.load_seed_events()
    groups = listings.load_groups()
    directory = listings.load_directory()
    return {
        "status": "ok" if _cache["events"] else ("warming_up" if _cache["last_fetched"] is None else "empty"),
        "last_fetched": _cache["last_fetched"],
        "total_events": len(_cache["events"]),
        "festivals": fest["count"],
        "listings": {
            "seed_events": seed["count"],
            "groups": groups["count"],
            "directory": directory["count"],
        },
        "sources": _cache["source_status"],
        "refreshing": _cache["refreshing"],
    }


async def _refresh_loop() -> None:
    while True:
        await asyncio.sleep(REFRESH_INTERVAL_SECONDS)
        await refresh_all()


@app.on_event("startup")
async def _startup() -> None:
    asyncio.create_task(refresh_all())
    asyncio.create_task(_refresh_loop())


@app.get("/")
def root() -> dict:
    return {
        "service": "Durham Community Events",
        "version": "1.0.0",
        "endpoints": ["/api/health", "/api/events", "/api/festivals",
                      "/api/seed-events", "/api/groups", "/api/directory",
                      "POST /api/refresh"],
        "refresh_interval_hours": REFRESH_INTERVAL_SECONDS // 3600,
    }


@app.get("/api/health")
def health() -> dict:
    return health_payload()


@app.get("/api/events")
async def list_events(
    city: str | None = Query(default=None, description="Filter by city, e.g. Whitby"),
    from_: str | None = Query(default=None, alias="from", description="Start date YYYY-MM-DD (default: today)"),
    to: str | None = Query(default=None, description="End date YYYY-MM-DD (default: +60 days)"),
) -> dict:
    if not _cache["events"] and not _cache["refreshing"]:
        await refresh_all()
    from_date = _parse_date_param(from_, "from") or _today()
    to_date = _parse_date_param(to, "to") or (from_date + timedelta(days=60))

    out: list[dict] = []
    for e in _cache["events"]:
        if city and city.lower() != "all" and (e.city or "").lower() != city.lower():
            continue
        if not e.start:
            continue
        try:
            start_date = datetime.fromisoformat(e.start).date()
        except ValueError:
            continue
        if start_date < from_date or start_date > to_date:
            continue
        out.append(e.to_dict())
    return {
        "events": out,
        "count": len(out),
        "last_fetched": _cache["last_fetched"],
        "filters": {"city": city, "from": from_date.isoformat(), "to": to_date.isoformat()},
        "sources": _cache["source_status"],
    }


@app.post("/api/refresh")
async def refresh_now() -> dict:
    return await refresh_all()


@app.get("/api/festivals")
def list_festivals() -> dict:
    return festivals.load()


@app.get("/api/seed-events")
def list_seed_events() -> dict:
    return listings.load_seed_events()


@app.get("/api/groups")
def list_groups() -> dict:
    return listings.load_groups()


@app.get("/api/directory")
def list_directory() -> dict:
    return listings.load_directory()
