"""A poll with thousands of new markets must finish and keep its work."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.modules.setdefault("requests", mock.MagicMock())  # the test job has no requests; nothing here goes online
import poll_polymarket as P  # noqa: E402

NOW = datetime(2026, 12, 22, 8, 0, tzinfo=timezone.utc)
EVENT = {"slug": "e", "title": "E", "id": "1"}


def market(i, closed=False):
    return {"conditionId": f"0x{i}", "clobTokenIds": '["t"]', "closed": closed,
            "outcomePrices": '["0.4","0.6"]', "volume": "10"}


def point(dt, prob):
    return {"timestamp": P.iso(dt), "impliedProbability": prob, "volume": None}


class BackfillBudgetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.t = 0.0
        for name, value in (("MARKETS_DIR", root / "markets"), ("ARCHIVE_DIR", root / "archive")):
            p = mock.patch.object(P, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(P, "backfill_history", side_effect=self.slow)
        self.backfill = p.start()
        self.addCleanup(p.stop)

    def slow(self, _ids):
        self.t += 1.0
        return [point(NOW - timedelta(days=2), 0.2), point(NOW + timedelta(minutes=5), 0.9)]

    def budget(self, seconds):
        return P.BackfillBudget(seconds, clock=lambda: self.t)

    def read(self, i):
        return json.loads((P.MARKETS_DIR / f"0x{i}.json").read_text())

    def test_every_market_is_saved_when_the_budget_runs_out(self):
        b = self.budget(3)
        for i in range(10):
            P.process_market(EVENT, market(i), NOW, b)
        self.assertEqual((self.backfill.call_count, b.done, b.deferred), (3, 3, 7))
        self.assertNotIn("backfillPending", self.read(0))
        self.assertTrue(self.read(9)["backfillPending"])
        self.assertEqual(len(self.read(9)["history"]), 1)

    def test_later_run_fills_in_the_past_without_replacing_our_readings(self):
        P.process_market(EVENT, market(1), NOW, self.budget(0))
        later = NOW + timedelta(minutes=30)
        P.process_market(EVENT, market(1), later, self.budget(5))
        rec = self.read(1)
        self.assertNotIn("backfillPending", rec)
        self.assertEqual([s["timestamp"] for s in rec["history"]],
                         [P.iso(NOW - timedelta(days=2)), P.iso(NOW), P.iso(later)])
        P.process_market(EVENT, market(1), later, self.budget(5))
        self.assertEqual(self.backfill.call_count, 1)

    def test_resolved_market_is_archived_even_with_no_budget(self):
        P.process_market(EVENT, market(2), NOW, self.budget(0))
        P.process_market(EVENT, market(2, closed=True), NOW + timedelta(hours=1), self.budget(0))
        self.assertFalse((P.MARKETS_DIR / "0x2.json").exists())
        self.assertTrue((P.ARCHIVE_DIR / "2026-12" / "0x2.json").exists())


if __name__ == "__main__":
    unittest.main()
