"""
Tests for trade / next-team / coach-change markets in scripts/movers_alerts.py:
they reach the digest and the instant channel even when negRisk is false, under
the same money floors, thresholds, cooldown and mute as everything else.

Run:  python -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import movers_alerts as ma  # noqa: E402
from test_alert_kinds import Harness, mk, ts  # noqa: E402

TRADE = "NBA: Players to be Traded Before the 2027 Trade Deadline"
Q = "Will Kevin Durant be traded before the 2027 NBA trade deadline?"
SLUG = "will-kevin-durant-be-traded-before-the-2027-nba-trade-deadline/"
MOVEMENT = [TRADE, "NBA: Steph Curry Next Team", "NBA Free Agency: DeMar DeRozan Next Team",
            "NBA: Next Head Coach Fired", "Next Los Angeles Lakers Head Coach",
            "NBA: First Coach to be Fired", "NBA Coaches Out Before the All-Star Break"]
NOT_MOVEMENT = ["NBA: 2026-27 Coach of the Year", "NBA: Next Coach of the Year", "NBA: 2026-27 COY",
                "NBA: Team to Make Playoffs", "NBA: Next Team to Win a Title",
                "NBA: Players to Average 25+ PPG in 2026-27", "NBA: 2027 Champion",
                "Thunder vs. Hawks", "", None]


def hist(a, b):
    """A move from a to b that both the 6h and the 24h windows see."""
    return [{"timestamp": ts(h), "impliedProbability": p}
            for h, p in ((25, a), (24, a), (7, a), (6, a), (0, b))]


class MovementTitleTest(unittest.TestCase):
    def test_titles(self):
        for t in MOVEMENT:
            self.assertTrue(ma.is_movement_market({"eventTitle": t}), t)
        for t in NOT_MOVEMENT:
            self.assertFalse(ma.is_movement_market({"eventTitle": t}), t)

    def test_coach_of_the_year_stays_in_awards(self):
        self.assertEqual(ma.market_category({"eventTitle": "NBA: 2026-27 Coach of the Year"}), "awards")


class MovementAlertTest(unittest.TestCase):
    def post(self, fn, a=0.20, b=0.35, title=TRADE, q=Q, **kw):
        h = Harness()
        try:
            m = mk("0x1", q, b, neg=False, title=title, **kw)
            return h.run([m], {"0x1": hist(a, b)}, fn=fn)
        finally:
            h.close()

    def test_non_negrisk_trade_market_posts(self):
        for fn in ("digest", "instant"):
            with self.subTest(fn):
                posted = self.post(fn)
                self.assertEqual(len(posted), 1)
                self.assertIn(SLUG, posted[0])
                self.assertIn("20.0% to 35.0%", posted[0])

    def test_non_negrisk_next_team_and_coach_change_post(self):
        for title in MOVEMENT[1:]:
            for fn in ("digest", "instant"):
                with self.subTest(title=title, fn=fn):
                    self.assertEqual(len(self.post(fn, title=title)), 1)

    def test_500_dollars_traded_does_not_post(self):
        for fn in ("digest", "instant"):
            with self.subTest(fn):
                self.assertEqual(self.post(fn, volume=500), [])

    def test_thin_order_book_does_not_post(self):
        for fn in ("digest", "instant"):
            with self.subTest(fn):
                self.assertEqual(self.post(fn, liquidity=500), [])

    def test_small_move_does_not_post(self):
        self.assertEqual(self.post("digest", 0.20, 0.215), [])    # 1.5pt < 2
        self.assertEqual(self.post("instant", 0.20, 0.23), [])    # 3pt < 4

    def test_instant_alert_puts_digest_in_cooldown(self):
        h = Harness()
        try:
            m = [mk("0x1", Q, 0.24, neg=False, title=TRADE)]
            hs = {"0x1": hist(0.20, 0.24)}
            self.assertEqual(len(h.run(m, hs)), 1)
            self.assertEqual(h.run(m, hs, fn="digest"), [])
        finally:
            h.close()

    def test_other_non_negrisk_events_stay_out_of_digest(self):
        for title in ("NBA: Team to Make Playoffs", "NBA: 2026-27 Coach of the Year"):
            self.assertEqual(self.post("digest", title=title, q="Will Omega win it?"), [], title)

    def test_single_game_stays_muted(self):
        for fn in ("digest", "instant"):
            self.assertEqual(self.post(fn, q="Pistons vs. Wizards"), [])


if __name__ == "__main__":
    unittest.main()
