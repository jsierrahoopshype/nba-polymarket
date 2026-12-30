"""The small files the pages load, and what stays out of the Resolved list."""

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_index  # noqa: E402
import build_page_data as pages  # noqa: E402

GAME = {"id": "100639", "label": "Games", "slug": "games"}
NBA = {"id": "745", "label": "NBA", "slug": "nba"}


def market(cid, event, resolved=False, game=False):
    return {"conditionId": cid, "eventId": event, "resolved": resolved,
            "tags": [NBA, GAME] if game else [NBA],
            "sparkline": [{"t": "2026-12-29T00:00:00Z", "p": 0.4}]}


class PageFiles(unittest.TestCase):
    def test_open_markets_all_stay_and_settled_props_go(self):
        kept = pages.page_markets([
            market("open", "1"), market("open-game", "2", game=True),
            market("settled-prop", "3", resolved=True, game=True),
            market("settled-prop-of-open-game", "2", resolved=True, game=True),
            market("settled-future", "4", resolved=True)])
        self.assertEqual([m["conditionId"] for m in kept],
                         ["open", "open-game", "settled-prop-of-open-game", "settled-future"])
        self.assertEqual(kept[1]["tags"], [{"id": "745"}, {"id": "100639"}])
        self.assertEqual(kept[0]["sparkline"], [{"p": 0.4}])

    def test_a_settled_market_without_an_event_is_not_kept_by_accident(self):
        kept = pages.page_markets([market("a", None), market("b", None, resolved=True, game=True)])
        self.assertEqual([m["conditionId"] for m in kept], ["a"])

    def test_entities_keep_the_directory(self):
        slim = pages.page_entities({"directory": [1], "markets": {"a": 1, "b": 2}}, {"a"})
        self.assertEqual(slim, {"directory": [1], "markets": {"a": 1}})

    def test_size_alert(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            (data / "pages").mkdir(parents=True)
            for name, size in (("pages/live.json", 16), ("index.json", 61), ("resolved.json", 16)):
                with open(data / name, "wb") as f:
                    f.truncate(size * pages.MB)
            self.assertEqual([x[0] for x in pages.too_big(data)],
                             ["data/pages/live.json", "data/resolved.json"])

    def test_no_page_loads_the_big_files(self):
        for path in [*(ROOT / "docs").glob("*.js"), *(ROOT / "docs").glob("*.html")]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("loadData('index.json')", text, path.name)
            self.assertNotIn("loadData('entities.json')", text, path.name)


class ResolvedList(unittest.TestCase):
    def test_props_out_winners_and_futures_in(self):
        rec = lambda slug, tags: {"slug": slug, "tags": tags}
        self.assertTrue(build_index.is_game_prop(rec("nba-phi-sac-2026-12-29-assists-jaylen-brown-5pt5", [NBA, GAME])))
        self.assertTrue(build_index.is_game_prop(rec(None, [GAME])))
        self.assertFalse(build_index.is_game_prop(rec("nba-phi-sac-2026-12-29", [NBA, GAME])))
        self.assertFalse(build_index.is_game_prop(rec("2026-nba-cup-winner", [NBA])))

    def test_the_outcome_says_who_won(self):
        out = build_index.settled_outcome
        game = {"outcomes": ["76ers", "Kings"]}
        self.assertEqual([out(game, 1.0), out(game, 0.0), out(game, None)], ["76ers", "Kings", None])
        self.assertEqual(out({"outcomes": ["Yes", "No"]}, 0.0), "No")
        over = {"question": "Nikola Jokić: Points O/U 29.5", "outcomes": ["Yes", "No"]}
        self.assertEqual([out(over, 1.0), out(over, 0.0)], ["Over", "Under"])
        self.assertEqual([out({}, 1.0), out({"outcomes": ["A"]}, 0.0), out({"outcomes": ["", None]}, 0.0)],
                         ["Yes", "No", "No"])

    def test_a_settled_market_has_no_sparkline(self):
        now = datetime(2026, 12, 30, tzinfo=timezone.utc)
        rec = {"conditionId": "x", "history": [
            {"timestamp": "2026-12-29T00:00:00Z", "impliedProbability": 0.4}]}
        self.assertEqual(len(build_index.build_entry(rec, now)["sparkline"]), 1)
        self.assertEqual(build_index.build_entry({**rec, "resolved": True}, now)["sparkline"], [])


if __name__ == "__main__":
    unittest.main()
