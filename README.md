# Durham Community — Events Backend (v1)

A small Python/FastAPI service that merges **real, live events for Durham
Region** (Whitby, Ajax, Pickering, Oshawa, Clarington) from public sources
into one JSON feed the Android app can consume. It also serves the static
Hindu festival calendar (37 festivals, 2027).

No events are invented anywhere in this service. Every event comes from a
live source fetch; if a source yields nothing, the service reports that
instead of making data up.

## Sources (status as of Dec 30, 2026)

| Source | How | Status |
|---|---|---|
| **Whitby Public Library (LibCal RSS)** | 3 RSS feeds, keyless | ✅ Working — 152 events per refresh |
| **Region of Durham calendar** | Month HTML, keyless | ✅ Working — 164 events (current month only) |
| **Ticketmaster Discovery API** | Free key, 5,000 calls/day | ⏸️ Skipped — no API key set yet |
| **Hindu festivals 2027** | Static file, mirrored from the app | ✅ 37 festivals |

Details and quirks of each source are documented at the top of its module
in `sources/` — read those before changing a feed URL.

**LibCal notes.** The feed endpoint is `/rss.php` (not `/rss`, which 404s)
and needs `iid=4186` plus a calendar id. `cid=-1` ("all calendars")
returns a valid feed with **zero** items, so the service polls the three
calendars that actually carry events: `7833` (34 items), `7835` (106),
`7837` (12). The feeds are technically malformed XML (a stray unescaped
`&` in a description); `feedparser` recovers all entries anyway. The
LibCal API 1.1 events endpoint returns 403, so RSS is the only route.
Only the Whitby library is covered — Ajax, Pickering and Oshawa libraries
run their own calendars and are not wired in yet.

**Durham calendar notes.** `robots.txt` allows the month view but forbids
any query-string variant (`/*/Month?*`, `/*/List?*`, `/*/Results?*`) with
`Crawl-delay: 15`. So this source reads **only the current month's grid**
from the homepage — no per-day pages, no next month. The grid is embedded
as a JavaScript-escaped HTML string; the parser decodes it and reads the
month `<table>` (time + title only — no venue or per-event URL in the
month view). Events marked `***CANCELLED***` are skipped. A plain
scripting User-Agent gets HTTP 403; the fetcher sends a browser UA.
Refresh rate is ~4 requests/day, far inside the crawl-delay spirit.

**Ticketmaster notes.** One geo search around Durham (lat 43.9, lon −79.0,
radius 50 km), next 60 days. Get a free key at
https://developer.ticketmaster.com/ (self-serve, no card) and set
`TICKETMASTER_API_KEY`. Without it the source is skipped gracefully.

**SeatGeek notes.** Indian and Tamil concerts only. One geo search around
Durham (lat 43.9, lon −79.0, radius 31 mi), next 60 days, plus one `q`
search per hunt term (bollywood, tamil, bhangra, indian, desi) centred on
Toronto (40 mi, so the whole GTA is covered); every candidate must match
an Indian/Tamil word or touring-artist list in its title, performers or
genres. Get a free Client ID at https://seatgeek.com/account/develop
(self-serve, no card; sign up with any email) and set
`SEATGEEK_CLIENT_ID`. Without it the source is skipped gracefully.
SeatGeek was added Dec 30, 2026 because the Ticketmaster developer
signup rejects free email providers. Verified Dec 30, 2026: SeatGeek
lists no Indian/Tamil concert near Toronto right now, so the source
yields 0 events until one appears — the filter working, not a failure
(the only `q=desi` hit was the band Desire in Oshawa, correctly
dropped).

**Deliberately not used:** Durham Happening (its terms forbid
republication) and Eventbrite (public search is dead; scraping it is
off-limits). Meetup's API needs a paid Pro subscription.

## Quick start

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # optional: add TICKETMASTER_API_KEY, SEATGEEK_CLIENT_ID
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000
```

Then:

```bash
curl http://127.0.0.1:8000/api/health
curl "http://127.0.0.1:8000/api/events?city=Whitby"
curl http://127.0.0.1:8000/api/festivals
curl -X POST http://127.0.0.1:8000/api/refresh
```

## API

- `GET /` — service info.
- `GET /api/health` — `status`, `last_fetched`, `total_events`,
  per-source status/counts/errors, festival count.
- `GET /api/events?city=&from=&to=` — merged events, sorted by start.
  `city` filters case-insensitively (`Whitby`, `Ajax`, …; `All` = no
  filter). `from`/`to` are `YYYY-MM-DD`; `from` defaults to today,
  `to` defaults to `from` + 60 days. Response:
  `{events: [...], count, last_fetched, filters, sources}`.
- `POST /api/refresh` — refresh all sources now, returns the health payload.
- `GET /api/festivals` — `{festivals: [{id, name, date}], count, note}`.

Event schema (one shape for every source):

```json
{
  "id": "libcal-4075292-2026-12-30",
  "title": "Babysitting Basics",
  "city": "Whitby",
  "venue": "Central Library - Meeting Room 1",
  "start": "2026-12-30T10:00:00-05:00",
  "end": "2026-12-30T18:00:00-05:00",
  "description": "Ages 11 - 15 Learn basic first aid ...",
  "price": null,
  "url": "https://whitbylibrary.libcal.com/event/4075292",
  "source": "libcal",
  "category": "Guest Speaker/Entertainer"
}
```

`price` is a human string or `null` when unknown. `venue`/`end`/
`description`/`category` are `null` when the source doesn't provide them.

## How refreshing works

- On startup, in the background; then every **6 hours**.
- On the first `/api/events` call when the cache is empty.
- On `POST /api/refresh`.
- Events are merged in source priority (LibCal, Durham, Ticketmaster),
  deduped by `(title, start, venue)`, sorted by start.
- If a source fails, the last good cached copy keeps serving and the
  failure is visible in `/api/health` under `sources`.

## Test each source individually

```bash
.venv/bin/python -m sources.libcal       # expect: LibCal: 152 events
.venv/bin/python -m sources.durham       # expect: Durham calendar: ~164 events (current month)
.venv/bin/python -m sources.ticketmaster # expect: skipped_no_key (or events, with a key)
.venv/bin/python -m sources.festivals    # expect: Festivals: 37
```

`sample-events.json` in this folder is a real `/api/events` response
captured Dec 30, 2026: **152 upcoming events** (146 LibCal / Whitby +
6 Durham calendar, Dec 30–31 — the rest of December's 164 are past),
spanning Dec 30, 2026 → Jan 30, 2027. The full merged cache behind it
held 307 events (152 + 164 − 9 duplicates).

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `TICKETMASTER_API_KEY` | _(unset)_ | Enables the Ticketmaster source |
| `SEATGEEK_CLIENT_ID` | _(unset)_ | Enables the SeatGeek source |

## Listings (groups, directory, seed events)

The app's content lists live here as JSON, mirrored from the Android
app's `SeedData` in `Models.kt`, so listing changes no longer need a
Play Store release:

| File | Endpoint | Count |
|---|---|---|
| `data/seed-events.json` | `GET /api/seed-events` | 52 verified seed events |
| `data/groups.json` | `GET /api/groups` | 48 verified joinable groups |
| `data/directory.json` | `GET /api/directory` | 49 verified directory listings |

Festivals work the same way (`data/festivals.json`, `GET /api/festivals`).

To update a listing: edit the JSON file on GitHub (web UI, no code),
push, and Render redeploys in ~2 minutes. Apps fetch the fresh lists
on their next visit. To re-mirror `Models.kt` after it changes, run
`python3 tools/convert_seed_data.py /path/to/Models.kt` from the repo
root and commit the regenerated files. Field names in the JSON match
the Kotlin data-class fields exactly.
| `LIBCAL_CIDS` | `7833,7835,7837` | Whitby LibCal calendar ids to poll |

## What the Android app needs next

1. **A data class matching the event schema above** (`id`, `title`,
   `city`, `venue`, `start`, `end`, `description`, `price`, `url`,
   `source`, `category`) and a Retrofit/OkHttp client for
   `GET /api/events` (plus `GET /api/festivals` for the Festivals tab).
2. **Local cache** (Room or DataStore): store the last fetched list with
   its `last_fetched` timestamp; show the cache immediately, refresh in
   the background.
3. **Fallback to the bundled seed data** when offline or when the backend
   is unreachable — the current hardcoded events stay as the offline
   fallback, clearly labelled as samples.
4. **Hosting.** The phone cannot reach `localhost`. Deploy this service
   somewhere with a public URL (a small VPS, Render/Fly.io free tier,
   PythonAnywhere, or the Legion via Tailscale) and point the app's base
   URL at it. Until then, the app can only use it on the same machine
   (emulator: `http://10.0.2.2:8000`).
5. **Later sources to add:** Ajax/Pickering/Oshawa public library
   calendars, city event pages (respecting each site's robots.txt), and
   Ticketmaster once a key exists. The `sources/` layout is built for
   that — one module per source, same `fetch() -> (events, status)`
   contract, register it in `app.py`'s `refresh_all()`.

## Known gotcha (already handled)

`sources/http.py` builds `httpx` clients with `trust_env=False` and passes
proxy/CA explicitly. Reason: on some hosts the `NO_PROXY` list contains
bracketed IPv6 literals (`[::1]`) that httpx cannot parse, and client
construction itself raises `InvalidURL: Invalid port: ':1]'`. If the
service ever moves hosts, that helper is the place to look first.
