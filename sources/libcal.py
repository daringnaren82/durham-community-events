"""Whitby Public Library — LibCal RSS feeds (keyless).

Feed discovery (Dec 30, 2026):
  * The LibCal RSS endpoint is ``/rss.php`` (NOT ``/rss`` — that 404s).
    It needs ``iid`` (institution id) and ``cid`` (calendar id):
    ``https://whitbylibrary.libcal.com/rss.php?iid=4186&m=month&cid=<id>``
  * The feed URL is published on the library's own calendars page as an
    ``<link rel="alternate" type="application/rss+xml">`` tag.
  * ``cid=-1`` ("all calendars") returns a valid feed with ZERO items, and
    ``cid=0`` / ``cid=1`` / ``cid=323`` / ``cid=324`` are also empty.
    The three calendars that actually carry events are 7833, 7835, 7837
    (found in the calendar-picker <option> values on the calendars page):
      - 7833:  34 items   7835: 106 items   7837:  12 items
  * The feeds are technically malformed XML (a stray unescaped ``&`` in an
    item description trips strict parsers), but feedparser recovers and
    returns every entry. The LibCal API 1.1 events endpoint, by contrast,
    returns 403 "You do not have permission", so RSS is the only route.
  * Each entry carries a rich ``libcal:`` namespace: libcal_date (YYYY-MM-DD),
    libcal_start / libcal_end (HH:MM:SS), libcal_location, libcal_campus,
    libcal_eventid, libcal_audience, libcal_description, plus <category> tags.

All Whitby library branches are in Whitby, so city is always "Whitby".
"""

from __future__ import annotations

import html as html_mod
import logging
import os

import feedparser

from .models import Event, clean_text, parse_local, slug

log = logging.getLogger("durham_events.libcal")

BASE = "https://whitbylibrary.libcal.com/rss.php"
IID = "4186"
# Calendar ids that return events. Overridable: LIBCAL_CIDS="7833,7835,7837"
DEFAULT_CIDS = ["7833", "7835", "7837"]


def feed_url(cid: str) -> str:
    return f"{BASE}?iid={IID}&m=month&cid={cid}"


def _entry_to_event(e) -> Event | None:
    title = html_mod.unescape((e.get("title") or "").strip())
    if not title:
        return None
    date = e.get("libcal_date") or ""
    start_raw = e.get("libcal_start") or ""
    end_raw = e.get("libcal_end") or ""
    if not date:
        return None
    start = parse_local(date, start_raw) if start_raw else parse_local(date, None)
    end = parse_local(date, end_raw) if end_raw else None
    event_id = str(e.get("libcal_eventid") or "")
    link = (e.get("link") or "").strip() or None
    if not event_id and link:
        event_id = link.rstrip("/").split("/")[-1]
    venue = html_mod.unescape((e.get("libcal_location") or "").strip()) or None
    campus = html_mod.unescape((e.get("libcal_campus") or "").strip()) or None
    if not venue:
        venue = campus
    tags = [t.get("term") for t in (e.get("tags") or []) if t.get("term")]
    category = tags[0] if tags else ((e.get("libcal_audience") or "").strip() or None)
    description = clean_text(e.get("libcal_description") or e.get("summary") or "")
    return Event(
        id=f"libcal-{event_id}-{date}" if event_id else f"libcal-{slug(title)}-{date}",
        title=title,
        city="Whitby",
        venue=venue,
        start=start,
        end=end,
        description=description,
        price=None,  # library programs are usually free, but some charge a fee
        url=link,
        source="libcal",
        category=category,
    )


def fetch(cids: list[str] | None = None) -> tuple[list[Event], dict]:
    """Fetch all configured LibCal calendars. Returns (events, status)."""
    if cids is None:
        cids = [c.strip() for c in os.environ.get("LIBCAL_CIDS", ",".join(DEFAULT_CIDS)).split(",") if c.strip()]
    events: list[Event] = []
    status: dict = {"feeds": {}}
    for cid in cids:
        url = feed_url(cid)
        try:
            parsed = feedparser.parse(url)
            entries = parsed.entries or []
            if getattr(parsed, "bozo", False):
                log.warning("LibCal cid=%s feed is malformed XML (%s); "
                            "feedparser still recovered %d entries",
                            cid, repr(parsed.bozo_exception)[:120], len(entries))
            feed_events = [ev for ev in (_entry_to_event(e) for e in entries) if ev]
            events.extend(feed_events)
            status["feeds"][cid] = {"status": "ok", "items": len(entries), "events": len(feed_events)}
        except Exception as exc:  # noqa: BLE001 - keep one bad feed from killing the refresh
            log.warning("LibCal cid=%s failed: %s", cid, exc)
            status["feeds"][cid] = {"status": "error", "error": str(exc)}
    status["status"] = "ok" if events else "empty"
    status["count"] = len(events)
    return events, status


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    evs, st = fetch()
    print(f"LibCal: {len(evs)} events  status={st}")
    for e in evs[:5]:
        print(f"  {e.start}  {e.title}  @ {e.venue}  [{e.category}]")
