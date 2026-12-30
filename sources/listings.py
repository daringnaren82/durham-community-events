"""Backend-served listings: seed events, groups, directory.

The app's content lists used to live only in the Android app's
``Models.kt`` (``SeedData``). They are mirrored here as JSON so listing
changes no longer need a Play Store release:

  * ``data/seed-events.json`` — the 32 verified seed events
  * ``data/groups.json``      — the 31 verified joinable groups
  * ``data/directory.json``   — the 49 verified directory listings

Festivals are served the same way by ``sources/festivals.py``.

Update flow: edit the JSON on GitHub (web UI, no code), push, Render
redeploys in ~2 minutes, apps fetch the fresh lists. To re-mirror
``Models.kt`` after it changes, run
``python3 tools/convert_seed_data.py /path/to/Models.kt`` from the repo
root and commit the regenerated files.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("durham_events.listings")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

FILES = {
    "seed_events": "seed-events.json",
    "groups": "groups.json",
    "directory": "directory.json",
}


def _load(key: str) -> dict:
    """Load one listings file. Returns {key: [...], count: n, note: ...}."""
    path = DATA_DIR / FILES[key]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get(key, [])
        return {key: items, "count": len(items), "note": data.get("note", "")}
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not load %s: %s", path.name, exc)
        return {key: [], "count": 0, "note": f"error: {exc}"}


def load_seed_events() -> dict:
    return _load("seed_events")


def load_groups() -> dict:
    return _load("groups")


def load_directory() -> dict:
    return _load("directory")


if __name__ == "__main__":
    for key in FILES:
        d = _load(key)
        print(f"{key}: {d['count']}")
        for item in d[key][:3]:
            print(f"  {item.get('id')}  {item.get('title') or item.get('name')}")
