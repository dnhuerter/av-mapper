import os
import re
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import releases  # noqa: E402
import search  # noqa: E402
import timeline  # noqa: E402

ITEM = ('<item><title>{t}</title><pubDate>{d} 00:00:00 +0100</pubDate><itunes:season>{s}</itunes:season>'
        '<itunes:episode>{e}</itunes:episode></item>')
# placeholder show: season 4 weekly, season 5 every 2 weeks on Fridays, plus a trailer that sets no rhythm
FEED = ('<rss xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
        + "".join(ITEM.format(t=f"S4 E{i}", d=d, s=4, e=i) for i, d in enumerate(["Fri, 04 Sep 2026", "Fri, 11 Sep 2026"], 1))
        + "".join(ITEM.format(t=f"Title {i}", d=d, s=5, e=41 + i) for i, d in enumerate(
            ["Fri, 30 Oct 2026", "Fri, 13 Nov 2026", "Fri, 27 Nov 2026", "Fri, 11 Dec 2026"], 1))
        + '<item><title>Trailer</title><pubDate>Tue, 15 Dec 2026 00:00:00 +0100</pubDate>'
          '<itunes:season>5</itunes:season><itunes:episodeType>trailer</itunes:episodeType></item>'
        + '</channel></rss>')
TODAY = date(2026, 12, 18)
LEAD = {"script": 21, "recording": 14, "cut": 7}


class ReleasesTest(unittest.TestCase):
    def plan(self):
        return releases.make_plan(releases.releases(FEED), TODAY, LEAD)

    def test_rhythm_and_deadlines(self):
        p = self.plan()
        self.assertEqual((p["every"], p["weekday"]), (14, 4))
        e = p["next"][0]
        self.assertEqual((e["episode"], e["release"], e["cut"], e["script"], e["recording"]),
                         (5, "2026-12-25", "2026-12-18", "2026-12-04", "2026-12-11"))
        self.assertEqual(p["next"][1]["release"], "2027-01-08")

    def test_running_numbers_and_no_season(self):
        self.assertEqual([r["episode"] for r in releases.releases(FEED)], [1, 2, 3, 4])  # not 42..45
        bare = re.sub(r"<itunes:(season|episode)>\d+</itunes:\1>", "", FEED)
        rs = releases.releases(bare)  # the 7-week pause before 30.10. starts the season
        self.assertEqual([(r["date"], r["episode"], r["season"]) for r in rs][0], ("2026-10-30", 1, None))
        self.assertEqual(releases.releases(bare.replace("Title 4", "Staffel 5, Folge 4"))[-1]["season"], 5)

    def test_answers(self):
        p = self.plan()
        cut = releases.answer(p, "Wann muss der nächste Schnitt spätestens stehen?", "de", TODAY)
        self.assertIn("Der Schnitt für S5E5 (Release Fr 25.12.) muss spätestens Fr 18.12. stehen. Das ist heute.", cut)
        self.assertIn("alle 2 Wochen freitags eine Folge, zuletzt S5E4 am Fr 11.12.\n", cut + "\n")
        # the script for S5E5 is past: the next one still to do is S5E6's
        self.assertIn("Das Skript für S5E6", releases.answer(p, "nächstes Skript spätestens?", "de", TODAY))
        full = releases.answer(p, "Produktionsplan", "de", TODAY)
        self.assertIn("S5E5: Release Fr 25.12. · Skript bis Fr 04.12. · Aufnahme bis Fr 11.12. · Schnitt bis Fr 18.12.", full)
        self.assertEqual(len(full.strip().splitlines()), 4)
        self.assertEqual(releases.answer(p, "memo Person A im Auto", "de", TODAY), "")

    def test_offline_cache_recall_and_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "feed.xml").write_text(FEED, encoding="utf-8")
            os.environ["AVMAPPER_FEED_URL"] = "https://example.com/feed.xml"
            try:
                with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):  # no network in tests
                    self.assertEqual(releases.plan(cache, TODAY, fetch=False)["next"][0]["release"], "2026-12-25")
                    self.assertTrue(search.reply_text({}, "Produktionsplan", cache).startswith("Recall: "))
                    self.assertNotIn("S5E5", search.reply_text({}, "Produktionsplan", cache, paths=False))  # shared project
            finally:
                del os.environ["AVMAPPER_FEED_URL"]
        page = timeline.html({}, releases.events(self.plan(), TODAY))
        self.assertIn('"step": "cut"', page)
        self.assertIn("planned</span>", page)
        self.assertNotIn('"2026-12-04"', page)  # past deadlines stay off the page


if __name__ == "__main__":
    unittest.main()
