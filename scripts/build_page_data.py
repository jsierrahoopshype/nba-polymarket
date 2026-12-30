"""
The two small files the pages load: data/pages/live.json and data/pages/entities.json.

data/index.json also holds every market settled in the last 7 days. In December
2026 that was 30,000 single-game props and 61 MB: too much for a phone, and for
the Cloudflare Worker that serves hoopsmatic.com/polymarket/. The pages show open
markets, so they get those, plus:
  - settled markets that are not single-game ones ("Settled" badges), and
  - settled markets of an event that still has open ones (a market page lists
    all the outcomes of its event).

Runs after build_index.py and build_entities.py, and reads what they wrote.
With --check-sizes it only prints the files that are too big, one per line.

Usage:
    python scripts/build_page_data.py
    python scripts/build_page_data.py --check-sizes
"""

import json
import sys
from pathlib import Path

from build_index import GAME_TAG, render_index

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MB = 1_000_000
# What a page can load, and GitHub's hard stop at 100 MB (a bigger file makes
# every push fail, so the whole tracker would stop).
PAGE_LIMIT = 15 * MB
REPO_LIMIT = 85 * MB


def is_game(market):
    return any(str(t.get("id")) == GAME_TAG for t in market.get("tags") or [])


def page_market(market):
    """An index entry with only what the pages read of its tags and sparkline."""
    slim = dict(market)
    slim["tags"] = [{"id": t.get("id")} for t in market.get("tags") or []]
    slim["sparkline"] = [{"p": x.get("p")} for x in market.get("sparkline") or []]
    return slim


def page_markets(markets):
    open_events = {m.get("eventId") for m in markets
                   if not m.get("resolved") and m.get("eventId")}
    return [page_market(m) for m in markets
            if not m.get("resolved") or not is_game(m) or m.get("eventId") in open_events]


def page_entities(entities, ids):
    slim = {k: v for k, v in entities.items() if k != "markets"}
    slim["markets"] = {k: v for k, v in (entities.get("markets") or {}).items() if k in ids}
    return slim


def too_big(data_dir=DATA_DIR):
    """(path, size, limit) of every file the pages or the repo cannot take."""
    found = []
    for path in sorted([*data_dir.glob("*.json"), *(data_dir / "pages").glob("*.json")]):
        for_pages = path.parent.name == "pages" or path.name == "resolved.json"
        limit = PAGE_LIMIT if for_pages else REPO_LIMIT
        size = path.stat().st_size
        if size > limit:
            found.append((path.relative_to(data_dir.parent).as_posix(), size, limit))
    return found


def read(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def main():
    if "--check-sizes" in sys.argv:
        for name, size, limit in too_big():
            print(f"{name} is {size / MB:.0f} MB (limit {limit / MB:.0f} MB)")
        return
    index = read("index.json")
    markets = page_markets(index.get("markets") or [])
    live = {"lastUpdated": index.get("lastUpdated"), "count": len(markets), "markets": markets}
    ids = {m["conditionId"] for m in markets}
    ids.update(m["conditionId"] for m in read("resolved.json").get("markets") or [])
    entities = page_entities(read("entities.json"), ids)

    out = DATA_DIR / "pages"
    out.mkdir(parents=True, exist_ok=True)
    (out / "live.json").write_text(render_index(live), encoding="utf-8")
    (out / "entities.json").write_text(
        json.dumps(entities, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote data/pages: {len(markets)} markets, {len(entities['markets'])} with players or teams.")


if __name__ == "__main__":
    main()
