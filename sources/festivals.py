"""Static festival calendar (2027).

The 42 festivals live in ``data/festivals.json``, mirrored from the Android
app's Festivals tab (Models.kt) so the backend and the app agree. Hindu dates
were verified Dec 30, 2026 against the published Hindu calendar (vedicdrishti.in,
New Delhi reckoning; Onam / Karva Chauth / Varalakshmi Vratam cross-checked
on rekhai.in, jatakam.net, pujadeep.com). Pongal is Jan 14 — the Toronto /
North America observance (Delhi lists Jan 15). Ramadan and the two Eids are
the expected Umm al-Qura dates, verified Dec 30, 2026; local moon sighting
can shift them by a day. A few dates can shift by a day by region or
tradition; local temples and mosques are the final word.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("durham_events.festivals")

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "festivals.json"


def load() -> dict:
    """Load festivals.json. Returns {'festivals': [...], 'count': n, 'note': ...}."""
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
        festivals = data.get("festivals", [])
        return {"festivals": festivals, "count": len(festivals), "note": data.get("note", "")}
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not load festivals.json: %s", exc)
        return {"festivals": [], "count": 0, "note": f"error: {exc}"}


if __name__ == "__main__":
    d = load()
    print(f"Festivals: {d['count']}")
    for fest in d["festivals"][:5]:
        print(f"  {fest['date']}  {fest['name']}")
