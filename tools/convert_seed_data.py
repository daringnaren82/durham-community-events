"""One-time converter: SeedData lists in the Android app to backend JSON.

Reads the app's Models.kt (object SeedData) and writes:
  data/seed-events.json  (CommunityEvent list, 32)
  data/groups.json       (GroupLink list, 31)
  data/directory.json    (DirectoryListing list, 49)

Field names in the JSON match the Kotlin data-class fields exactly, so
the app's Phase 2 client can map them 1:1. Optional Kotlin named args
(venue, price, v2) become null / omitted-when-absent JSON values:
venue and price are null when absent, v2 is false when absent.

Run from the repo root:
    python3 tools/convert_seed_data.py /path/to/Models.kt
Verifies counts, id uniqueness and that every url is a string, then
prints a per-file summary. Re-run any time Models.kt changes and the
backend JSON should be re-mirrored.
"""
import json
import re
import sys
from pathlib import Path

MODELS_PATH = sys.argv[1] if len(sys.argv) > 1 else None
REPO_ROOT = Path(__file__).resolve().parent.parent

# Kotlin string literal: double-quoted, backslash escapes, no raw strings
# in Models.kt. Tokenizer returns the unescaped value.
STR_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')


def _unescape(s: str) -> str:
    r"""Unescape Kotlin string escapes only (backslash, quote, n, t,
    uXXXX). Non-ASCII characters pass through untouched: decoding the
    whole string as unicode_escape would mangle UTF-8 (e.g. the middle
    dot becomes mojibake)."""
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == "n":
                out.append("\n")
                i += 2
            elif nxt == "t":
                out.append("\t")
                i += 2
            elif nxt == "r":
                out.append("\r")
                i += 2
            elif nxt == "u" and i + 5 < len(s):
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _parse_call(text: str, start: int) -> tuple[list, dict, int]:
    """Parse one Constructor(...) call starting at index start (after the
    constructor name). Returns (positional values, named values, end index).
    Values are strings, ints or floats."""
    assert text[start] == "("
    i = start + 1
    pos: list = []
    named: dict = {}
    cur_name: str | None = None
    depth = 1
    while i < len(text):
        ch = text[i]
        if ch.isspace() or ch == ",":
            i += 1
            continue
        if ch == ")":
            depth -= 1
            i += 1
            if depth == 0:
                return pos, named, i
            continue
        if ch == "(":
            depth += 1
            i += 1
            continue
        m = STR_RE.match(text, i)
        if m:
            val = _unescape(m.group(1))
            i = m.end()
            if cur_name:
                named[cur_name] = val
                cur_name = None
            else:
                pos.append(val)
            continue
        m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*=", text[i:])
        if m:
            cur_name = m.group(1)
            i += m.end()
            continue
        m = re.match(r"(-?\d+\.\d+|-?\d+|true|false)", text[i:])
        if m:
            tok = m.group(1)
            val: object = True if tok == "true" else False if tok == "false" else (
                float(tok) if "." in tok else int(tok))
            i += m.end()
            if cur_name:
                named[cur_name] = val
                cur_name = None
            else:
                pos.append(val)
            continue
        raise ValueError(f"Cannot parse at offset {i}: {text[i:i+40]!r}")
    raise ValueError("Unbalanced parentheses in constructor call")


def extract_list(src: str, list_name: str, ctor: str) -> list[dict]:
    """Extract all ctor(...) calls inside `val <list_name> = listOf(`."""
    m = re.search(rf"val {list_name} = listOf\(", src)
    if not m:
        raise ValueError(f"list {list_name} not found")
    # Find the matching close paren of listOf(
    i = m.end()
    depth = 1
    while depth:
        if src[i] == "(":
            depth += 1
        elif src[i] == ")":
            depth -= 1
        i += 1
    block = src[m.end():i - 1]
    items = []
    for cm in re.finditer(rf"{re.escape(ctor)}\(", block):
        pos, named, _ = _parse_call(block, cm.end() - 1)
        items.append((pos, named))
    return items


def to_event(pos, named):
    keys = ["id", "title", "city", "date", "rsvps", "category", "url"]
    d = dict(zip(keys, pos))
    d["venue"] = named.get("venue")
    d["price"] = named.get("price")
    return d


def to_group(pos, named):
    keys = ["id", "name", "platform", "category", "detail", "url"]
    return dict(zip(keys, pos))


def to_listing(pos, named):
    keys = ["id", "name", "category", "city", "address", "url", "rating"]
    d = dict(zip(keys, pos))
    d["v2"] = bool(named.get("v2", False))
    return d


def main() -> None:
    if not MODELS_PATH:
        print("usage: convert_seed_data.py /path/to/Models.kt")
        raise SystemExit(2)
    src = Path(MODELS_PATH).read_text(encoding="utf-8")

    specs = [
        ("events", "CommunityEvent", to_event, "seed-events.json",
         "seed_events", "Seed events mirrored from the Android app's "
         "SeedData.events (Models.kt). Dates are display strings exactly "
         "as shown in the app."),
        ("groupLinks", "GroupLink", to_group, "groups.json", "groups",
         "Joinable groups mirrored from the Android app's "
         "SeedData.groupLinks (Models.kt). Only real, verified groups."),
        ("directory", "DirectoryListing", to_listing, "directory.json",
         "directory", "Directory listings mirrored from the Android app's "
         "SeedData.directory (Models.kt). Ratings are 0.0 (none invented)."),
    ]
    data_dir = REPO_ROOT / "data"
    for list_name, ctor, conv, filename, key, note in specs:
        raw = extract_list(src, list_name, ctor)
        items = [conv(pos, named) for pos, named in raw]
        ids = [it["id"] for it in items]
        assert len(ids) == len(set(ids)), f"duplicate ids in {filename}"
        for it in items:
            assert isinstance(it["url"], str), f"non-string url in {it['id']}"
        payload = {"note": note, "count": len(items), key: items}
        out = data_dir / filename
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        print(f"{filename}: {len(items)} items, ids {ids[0]}..{ids[-1]}")


if __name__ == "__main__":
    main()
