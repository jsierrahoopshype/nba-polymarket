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

    def test_a_failure_is_never_saved_as_no_past_prices(self):
        self.backfill.side_effect = RuntimeError("410 Gone")
        b = self.budget(1000)
        for i in range(20):
            P.process_market(EVENT, market(i), NOW, b)
        self.assertEqual((self.backfill.call_count, b.failed, b.deferred), (5, 5, 15))
        self.assertTrue(all(self.read(i)["backfillPending"] for i in range(20)))

    def test_markets_wrongly_marked_done_are_repaired_once(self):
        P.process_market(EVENT, market(3), NOW, self.budget(0))
        path = P.MARKETS_DIR / "0x3.json"
        rec = self.read(3)
        del rec["backfillPending"]          # as saved while the old address was dead
        path.write_text(json.dumps(rec))
        for _ in range(2):
            P.process_market(EVENT, market(3), NOW + timedelta(minutes=30), self.budget(5))
        self.assertEqual(self.backfill.call_count, 1)
        self.assertEqual(self.read(3)["history"][0]["impliedProbability"], 0.2)

    def test_older_markets_are_left_alone(self):
        self.assertFalse(P.needs_backfill({"history": [point(NOW - timedelta(days=30), 0.5)]}))

    def test_resolved_market_is_archived_even_with_no_budget(self):
        P.process_market(EVENT, market(2), NOW, self.budget(0))
        P.process_market(EVENT, market(2, closed=True), NOW + timedelta(hours=1), self.budget(0))
        self.assertFalse((P.MARKETS_DIR / "0x2.json").exists())
        self.assertTrue((P.ARCHIVE_DIR / "2026-12" / "0x2.json").exists())


class PriceHistoryFormatTest(unittest.TestCase):
    def test_reads_every_page_of_the_v2_answer(self):
        pages = [{"data": [{"timestamp": 1796929680, "price": 0.25, "resolution_seconds": 3600}],
                  "pagination": {"has_more": True, "next_cursor": "abc"}},
                 {"data": [{"timestamp": 1796933280, "price": 0.3}], "pagination": {"has_more": False}}]
        with mock.patch.object(P, "http_get", side_effect=pages) as get:
            out = P.backfill_history(["t1"])
        self.assertEqual([s["impliedProbability"] for s in out], [0.25, 0.3])
        self.assertEqual(get.call_args_list[1].kwargs["params"]["cursor"], "abc")
        self.assertEqual(get.call_args_list[0].kwargs["params"]["token_id"], "t1")

    def test_an_unexpected_answer_counts_as_a_failure(self):
        with mock.patch.object(P, "http_get", return_value={"history": []}):
            with self.assertRaises(KeyError):
                P.backfill_history(["t1"])


if __name__ == "__main__":
    unittest.main()
