"""
Market pages are noindex: every page under /polymarket/market/ carries exactly
one <meta name="robots" content="noindex, follow"> in <head>; no other page type
gets a robots meta. Market URLs stay out of the sitemap except the ones already
listed, and only until MARKET_SITEMAP_LAST_DAY.

Run:  python -m unittest discover -s tests
"""

import json
import re
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_entities as be  # noqa: E402

ROBOTS = re.compile(r'<meta name="robots"[^>]*>')
NOINDEX = '<meta name="robots" content="noindex, follow">'


def head(html):
    return html.split("</head>", 1)[0]


MARKET = {"slug": "nba-test-market", "conditionId": "0xabc",
          "question": "Will the Jazz win?", "eventTitle": "Jazz vs. Suns"}


class RobotsMetaTest(unittest.TestCase):
    def test_market_page_has_exactly_one_noindex_in_head(self):
        html = be.market_page(MARKET)
        self.assertEqual(ROBOTS.findall(html), [NOINDEX])
        self.assertIn(NOINDEX, head(html))
        # canonical unchanged: still self (the Worker maps it to hoopsmatic.com)
        self.assertIn(f'<link rel="canonical" href="{be.SITE_BASE}/docs/market/nba-test-market/">', html)

    def test_other_page_types_have_no_robots_meta(self):
        pages = [
            be.entity_page("player", "x", "X", "UTA", "", [MARKET]),
            be.entity_page("team", "utah-jazz", "Utah Jazz", "NBA team", "", []),
            be.directory_page("player", "NBA Players", []),
            be.directory_page("team", "NBA Teams", []),
        ]
        for html in pages:
            self.assertEqual(ROBOTS.findall(html), [])

    def test_hand_written_pages_have_no_robots_meta(self):
        for rel in ["index.html", "movers.html", "resolved.html", "market.html"]:
            self.assertEqual(ROBOTS.findall((ROOT / "docs" / rel).read_text(encoding="utf-8")), [], rel)

    def test_committed_market_pages_all_tagged(self):
        """Every existing generated market page carries exactly one tag in <head>."""
        n = 0
        for d in (ROOT / "docs" / "market").iterdir():
            html = (d / "index.html").read_text(encoding="utf-8")
            self.assertEqual(ROBOTS.findall(html), [NOINDEX], d.name)
            self.assertIn(NOINDEX, head(html), d.name)
            n += 1
        self.assertGreater(n, 1000)

    def test_committed_entity_pages_untagged(self):
        for sub in ["player", "team"]:
            for d in list((ROOT / "docs" / sub).iterdir())[:50]:
                html = (d / "index.html").read_text(encoding="utf-8")
                self.assertEqual(ROBOTS.findall(html), [], d)
        for sub in ["players", "teams"]:
            html = (ROOT / "docs" / sub / "index.html").read_text(encoding="utf-8")
            self.assertEqual(ROBOTS.findall(html), [], sub)


class SitemapMarketKeysTest(unittest.TestCase):
    def test_cutoff_date_constant(self):
        self.assertEqual(be.MARKET_SITEMAP_LAST_DAY, date(2027, 1, 5))


class GeneratorBuildTest(unittest.TestCase):
    """Runs the real generator (main) in a temp tree: one market already in the
    sitemap (legacy) and one brand-new market."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.docs = self.tmp / "docs"
        self.data = self.tmp / "data"
        self.docs.mkdir()
        self.data.mkdir()
        for rel in ["index.html", "movers.html", "resolved.html"]:
            shutil.copy(ROOT / "docs" / rel, self.docs / rel)
        legacy = dict(MARKET, slug="nba-legacy-market", conditionId="0x1",
                      question="Legacy market?")
        new = dict(MARKET, slug="nba-brand-new-market", conditionId="0x2",
                   question="Brand new market?")
        (self.data / "index.json").write_text(json.dumps({"markets": [legacy, new]}), encoding="utf-8")
        # state as it was before this change: the legacy market was listed
        (self.data / "sitemap_lastmod.json").write_text(json.dumps({
            "": ["old", "2026-10-01T00:00:00Z"],
            "market/nba-legacy-market/": ["old", "2026-10-01T00:00:00Z"],
        }), encoding="utf-8")
        self.patches = [
            mock.patch.object(be, "DOCS_DIR", self.docs),
            mock.patch.object(be, "DATA_DIR", self.data),
            mock.patch.object(be, "INDEX_PATH", self.data / "index.json"),
            mock.patch.object(be, "ENTITIES_PATH", self.data / "entities.json"),
            mock.patch.object(be, "SITEMAP_STATE_PATH", self.data / "sitemap_lastmod.json"),
            mock.patch.object(be.slm, "now_iso", lambda: "2026-12-01T09:00:00Z"),
        ]
        for p in self.patches:
            p.start()
        be.CONTENT_HASH.clear()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        be.CONTENT_HASH.clear()
        shutil.rmtree(self.tmp)

    def sitemap(self):
        return (self.docs / "sitemap.xml").read_text(encoding="utf-8")

    def market_locs(self):
        return re.findall(r"<loc>(https://hoopsmatic.com/polymarket/market/[^<]+)</loc>", self.sitemap())

    def test_new_market_page_tagged_and_not_in_sitemap(self):
        be.main(build_date=date(2026, 12, 1))
        html = (self.docs / "market" / "nba-brand-new-market" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(ROBOTS.findall(html), [NOINDEX])
        self.assertIn(NOINDEX, head(html))
        self.assertNotIn("nba-brand-new-market", self.sitemap())
        # legacy market kept until the cutoff, lastmod = go-live build (page changed)
        self.assertEqual(self.market_locs(), ["https://hoopsmatic.com/polymarket/market/nba-legacy-market/"])
        self.assertIn("market/nba-legacy-market/</loc><lastmod>2026-12-01T09:00:00Z", self.sitemap())
        # non-market pages keep the content-hash rule and get no robots meta
        team = (self.docs / "team" / "utah-jazz" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(ROBOTS.findall(team), [])

    def test_last_day_still_lists_legacy_markets(self):
        be.main(build_date=date(2027, 1, 5))
        self.assertEqual(len(self.market_locs()), 1)

    def test_build_after_cutoff_lists_zero_market_urls(self):
        be.main(build_date=date(2026, 12, 1))
        be.CONTENT_HASH.clear()
        be.main(build_date=date(2027, 1, 6))
        self.assertEqual(self.market_locs(), [])
        self.assertNotIn("/market/", self.sitemap())
        self.assertIn("<loc>https://hoopsmatic.com/polymarket/</loc>", self.sitemap())
        state = json.loads((self.data / "sitemap_lastmod.json").read_text(encoding="utf-8"))
        self.assertFalse([k for k in state if k.startswith("market/")])
        # and it stays out: later builds don't bring market URLs back
        be.CONTENT_HASH.clear()
        be.main(build_date=date(2027, 3, 1))
        self.assertEqual(self.market_locs(), [])


if __name__ == "__main__":
    unittest.main()
