import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import timeline  # noqa: E402
from report_mail import mail_html, status_text  # noqa: E402

ARCHIVE = {
    "/rec/ZOOM0001_Tr1.WAV": {"display_name": "Person A, voice track, studio, mic 1", "session": "s1", "kind": "interview",
                              "recorded_at": "2026-11-07T10:00:00", "duration_s": 3600, "score": 4,
                              "transcript": "we talk about the harbour"},
    "/rec/ZOOM0001_Tr2.WAV": {"display_name": "Person B, voice track, studio, mic 2", "session": "s1", "kind": "interview",
                              "recorded_at": "2026-11-07T10:00:00", "duration_s": 3600, "score": 3},
    "/rec/ZOOM0001_TrLR.WAV": {"display_name": "ambience, field recorder", "session": "s1", "kind": "ambience",
                               "recorded_at": "2026-11-07T10:00:00", "duration_s": 3500},
    "/rec/memo.m4a": {"display_name": "voice memo </script>", "kind": "memo", "outdoors": True,
                      "recorded_at": "2026-11-08T19:00:00", "duration_s": 60},
    "/rec/old.wav": {"display_name": "undated", "kind": "other"},
}


class TimelineTest(unittest.TestCase):
    def test_sessions_group_tracks(self):
        ss = timeline.sessions(ARCHIVE, {"/rec/memo.m4a"})
        self.assertEqual([len(s["tracks"]) for s in ss], [3, 1, 1])
        self.assertEqual(ss[0]["kind"], "interview")  # ambience track does not recolour the session
        self.assertEqual(ss[0]["score"], 3)
        self.assertTrue(ss[1]["new"] and ss[1]["outdoors"])
        self.assertIsNone(ss[2]["at"])  # undated last
        self.assertEqual(timeline.status(ARCHIVE), {"sessions": 3, "hours": (3600 + 60) / 3600, "tracks": 5})

    def test_html_embeds_searchable_data_safely(self):
        page = timeline.html(ARCHIVE)
        self.assertIn("we talk about the harbour", page)
        self.assertNotIn("memo </script>", page)  # cannot break out of the script tag

    def test_png(self):
        try:
            import matplotlib  # noqa: F401,F811
        except ImportError:
            self.skipTest("matplotlib only in .venv-analysis")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "t.png")
            timeline.png(ARCHIVE, ["/rec/memo.m4a"], str(out), lang="de")
            self.assertEqual(out.read_bytes()[:4], b"\x89PNG")

            chart = Path(d, "distribution.png")
            timeline.chart_png(timeline.distribution(ARCHIVE, "de"), str(chart), "de")
            self.assertEqual(chart.read_bytes()[:4], b"\x89PNG")

    def test_status_line(self):
        project = {"documents": [{"kind": "script"}, {"kind": "plan"}],
                   "plan": [{"date": "2026-11-01"}, {"date": "2026-11-12"}]}
        text = status_text(timeline.status(ARCHIVE), project, date(2026, 11, 9), lang="en")
        self.assertEqual(text, "Archive: 3 sessions, 1.0 h, 5 tracks. Project: 1 scripts, next planned recording Thursday, 2026-11-12.")

        self.assertEqual(status_text(timeline.status(ARCHIVE), project, date(2026, 11, 9), lang="en", archive=False),
                         "Project: 1 scripts, next planned recording Thursday, 2026-11-12.")

    def test_mail_html(self):
        page = mail_html("New recording: <A>", "First.\n\n――――\n\nSecond.", timeline.status(ARCHIVE), "http://localhost:8765/timeline.html", True, lang="en")
        self.assertIn("&lt;A&gt;", page)
        self.assertIn('src="cid:timeline"', page)
        self.assertIn('<a href="http://localhost:8765/timeline.html"><img', page)  # Gmail keeps http links, not file://
        self.assertIn("<hr", page)
        self.assertIn(">3</div><div style=\"font-size:13px;color:#6b675e\">sessions", page)

    def test_unassigned_session(self):
        archive = {"/rec/a.m4a": {"kind": "memo", "unassigned": True, "story": "One person talks, outside in the street."},
                   "/rec/b.wav": {"kind": "ambience", "session": "s2", "unassigned": True},
                   "/rec/c.wav": {"kind": "interview", "session": "s2", "script": "E1"}}
        ss = {s["id"]: s for s in timeline.sessions(archive)}
        self.assertTrue(ss["/rec/a.m4a"]["unassigned"])
        self.assertFalse(ss["s2"]["unassigned"])  # one assigned track places the session
        self.assertEqual(ss["/rec/a.m4a"]["tracks"][0]["story"], "One person talks, outside in the street.")

    def test_headline_tells_the_story(self):
        from report_mail import headline
        self.assertEqual(headline(7, [("studio_interview", ["Person A", "Person B"], "2026-11-07T10:00:00")], lang="en"),
                         "The archive holds 7 sessions. Person A recorded a new studio interview with Person B on Saturday.")
        self.assertEqual(headline(3, [("memo", [], None)], lang="en"), "The archive holds 3 sessions. A new voice memo arrived.")
        self.assertEqual(headline(7, [("interview", ["Person A", "Person B"], "2026-11-07")], lang="de"),
                         "Das Archiv umfasst 7 Sessions. Person A hat am Samstag ein neues Interview mit Person B aufgenommen.")


if __name__ == "__main__":
    unittest.main()
