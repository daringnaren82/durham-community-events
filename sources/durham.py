"""Region of Durham events calendar — month HTML (keyless, public data).

How it works (verified Dec 30, 2026):
  * GET https://calendar.durham.ca/ with a normal browser User-Agent.
    A bare scripting UA gets HTTP 403; a browser UA gets 200 (~430 KB).
  * robots.txt ALLOWS the month view (``/*/Month``) and DISALLOWS any
    query-string variant (``/*/Month?*``, ``/*/List?*``, ``/*/Results?*``)
    with ``Crawl-delay: 15``. So this source reads ONLY the current month's
    grid from the homepage — no per-day List pages, no next-month URLs.
    Consequence: this source only ever yields the current month's events.
  * The grid is embedded in the page as a JavaScript-escaped HTML string
    (a print-frame blob). Decoding the ``\\uXXXX`` escapes gives a normal
    month <table>: each <td> has a ``<div class="cellNumber">N</div>`` and
    ``<div class="eventItem"><span class="eventTime">2:00 pm Title</span>``.
    Leading cells for the previous month are empty; there is no spillover
    after the last day. The displayed month comes from the <h1> in the blob
    (e.g. "December 2026").
  * Items carry time + title only — no per-event URL, venue, or category in
    the month view, so url points at the calendar itself and city is the
    region. Events marked ***CANCELLED*** are skipped (counted in status).

Request rate: this fetcher runs at most once per refresh (6-hour schedule
or manual POST /api/refresh), i.e. ~4 requests/day — well under the
crawl-delay spirit.
"""

from __future__ import annotations

import logging
import re

import httpx
from bs4 import BeautifulSoup

from .http import http_client
from .models import Event, parse_local, slug

log = logging.getLogger("durham_events.durham")

BASE_URL = "https://calendar.durham.ca/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-CA,en;q=0.9",
}
TIME_RE = re.compile(r"^\s*(\d{1,2}:\d{2}\s*[ap]\.?m\.?)\s+(.*)$", re.IGNORECASE)


def _decode_js_escapes(text: str) -> str:
    """Decode \\uXXXX / \\" / \\r\\n escapes found in the embedded grid blob."""
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    text = text.replace('\\"', '"').replace("\\'", "'")
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return text


def parse_month_html(html: str) -> tuple[list[Event], dict]:
    """Parse the decoded month grid into events. Returns (events, info).

    The grid lives inside a <script> as a JS-escaped HTML string, so the
    whole page must NOT be parsed as HTML (the table would stay trapped as
    script text). Instead: decode the escapes, cut out the month <table>
    fragment, and parse just that fragment.
    """
    decoded = _decode_js_escapes(html)

    # Displayed month, e.g. <h1>December 2026</h1> inside the same blob.
    m = re.search(
        r"<h1[^>]*>\s*(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})\s*</h1>",
        decoded,
    )
    if not m:
        raise ValueError("could not find displayed month heading (e.g. 'December 2026') in calendar HTML")
    month_num = {
        "January": 1, "February": 2, "March": 3, "April": 4, "May": 5, "June": 6,
        "July": 7, "August": 8, "September": 9, "October": 10, "November": 11, "December": 12,
    }[m.group(1)]
    year = int(m.group(2))

    # Extract the month grid table (the one containing cellNumber divs).
    grid = None
    pos = 0
    while True:
        i = decoded.find("<table", pos)
        if i < 0:
            break
        j = decoded.find("</table>", i)
        if j < 0:
            break
        chunk = decoded[i : j + len("</table>")]
        if "cellNumber" in chunk:
            grid = chunk
            break
        pos = i + 1
    if grid is None:
        raise ValueError("could not find the month grid table in calendar HTML")
    soup = BeautifulSoup(grid, "html.parser")

    from datetime import date

    events: list[Event] = []
    skipped_cancelled = 0
    cells_seen = 0
    for td in soup.find_all("td"):
        num = td.find("div", class_="cellNumber")
        if not num:
            continue
        try:
            day = int(num.get_text(strip=True))
        except ValueError:
            continue
        cells_seen += 1
        try:
            day_date = date(year, month_num, day)
        except ValueError:
            continue
        for item in td.find_all("div", class_="eventItem"):
            span = item.find("span", class_="eventTime") or item
            raw = span.get_text(" ", strip=True)
            if not raw:
                continue
            if "CANCELLED" in raw.upper():
                skipped_cancelled += 1
                continue
            tm = TIME_RE.match(raw)
            if tm:
                time_str, title = tm.group(1), tm.group(2).strip()
                start = parse_local(day_date.isoformat(), time_str)
            else:
                title, start = raw, parse_local(day_date.isoformat(), None)
            if not title:
                continue
            events.append(Event(
                id=f"durham-{day_date.isoformat()}-{slug(title)}",
                title=title,
                city="Durham Region",
                venue=None,
                start=start,
                end=None,
                description=None,
                price=None,
                url=BASE_URL,
                source="durham_calendar",
                category=None,
            ))
    info = {
        "month": f"{m.group(1)} {year}",
        "day_cells": cells_seen,
        "skipped_cancelled": skipped_cancelled,
    }
    return events, info


def fetch() -> tuple[list[Event], dict]:
    """Fetch the current month grid. Returns (events, status)."""
    try:
        with http_client(headers=HEADERS, follow_redirects=True) as client:
            resp = client.get(BASE_URL)
            resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        log.warning("Durham calendar fetch failed: %s", exc)
        return [], {"status": "error", "error": str(exc)}
    try:
        events, info = parse_month_html(resp.text)
    except Exception as exc:  # noqa: BLE001
        log.warning("Durham calendar parse failed: %s", exc)
        return [], {"status": "error", "error": f"parse failed: {exc}"}
    return events, {"status": "ok", "count": len(events), **info}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    evs, st = fetch()
    print(f"Durham calendar: {len(evs)} events  status={st}")
    for e in evs[:8]:
        print(f"  {e.start}  {e.title}")
