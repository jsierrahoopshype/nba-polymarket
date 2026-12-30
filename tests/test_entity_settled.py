"""A player or team with nothing open gets a note and a few results, not a week of props."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_entities as be  # noqa: E402


def settled(i, **more):
    return {"conditionId": f"0x{i}", "question": f"Points O/U {i}.5 <b>", "resolved": True, "volume": i,
            "resolvedAt": f"2026-12-{10 + i:02d}T05:00:00Z", "outcome": "Over",
            "eventSlug": f"nba-den-lal-2026-12-{9 + i:02d}", **more}


def page(markets):
    return be.entity_page("player", "x", "Player X", "DEN", None, markets)


class SettledOnly(unittest.TestCase):
    def test_newest_eight_with_result_and_game_day(self):
        html = page([settled(i) for i in range(1, 15)])
        self.assertIn("No open markets on Player X right now.", html)
        self.assertEqual(html.count('class="res"'), be.RECENT_SETTLED)
        self.assertLess(html.index("market.html?id=0x14"), html.index("market.html?id=0x13"))
        self.assertIn("Over · Dec 23", html)
        self.assertNotIn("O/U 14.5 <b>", html)
        self.assertIn('"ids": []', html)

    def test_no_outcome_and_no_game(self):
        self.assertEqual(be.settled_note(settled(1, outcome=None, eventSlug="nba-mvp")), "Dec 11")

    def test_one_open_market_keeps_the_normal_page(self):
        html = page([settled(1), {**settled(2), "resolved": False}])
        self.assertNotIn("Recently settled", html)
        self.assertIn('"ids": ["0x1", "0x2"]', html)


if __name__ == "__main__":
    unittest.main()
