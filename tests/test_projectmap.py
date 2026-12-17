import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import projectmap  # noqa: E402

ARCHIVE = {
    "/rec/a1.wav": {"display_name": "Person A, voice track", "session": "s1", "kind": "studio", "recorded_at": "2026-11-07T10:00:00",
                    "duration_s": 1800, "episode_dir": "/edit/01_S01E01 Folge 1", "script": "Folge 1 Person B.txt",
                    "people": ["Person A"], "places": ["small_room", "Harbour"]},
    "/rec/memo.m4a": {"display_name": "voice memo", "kind": "memo", "recorded_at": "2026-11-08T19:00:00", "duration_s": 60,
                      "unassigned": True, "people": ["Person A"]},
}
PROJECT = {
    "documents": [{"name": "Skripte Person B/Folge 1 Person B.txt", "kind": "script", "roles": [], "places": []},
                  {"name": "Folge 2.txt", "kind": "script", "roles": [], "places": []},
                  {"name": "notes.txt", "kind": "other", "roles": [], "places": []},
                  {"name": "Reise.txt", "kind": "other", "roles": [], "places": ["Lighthouse"]}],
    "plan": [{"date": "2026-11-07", "people": [{"name": "Person A"}], "location": "Harbour"},
             {"date": "2026-11-01", "people": [{"name": "Person C"}]},
             {"date": "2026-12-24", "people": [{"name": "Person D"}]}],
    "workspace": {"episodes": {"S1E1": {"status": "mastered"}, "S1E3": {"status": "in edit"}}},
    "memory": {"name": {"name": "SHOW"}, "people": {"Person A": {"role": "host"}, "Person B": {"role": "author", "home": "Town"}},
               "places": {"Harbour": {}, "Lighthouse": {}},
               "scripts": [{"script": "Skripte Person A/Folge 1 Person A.txt", "takes": 1,
                            "versions": [{"name": "Skripte Person A/Folge 1 Person A.txt", "owner": "Person A"},
                                         {"name": "Skripte Person B/Folge 1 Person B.txt", "owner": "Person B"}]}]},
}


class ProjectMapTest(unittest.TestCase):
    def test_links_and_gaps(self):
        g = projectmap.graph(ARCHIVE, PROJECT, date(2026, 12, 17))
        edges = set(map(tuple, g["edges"]))
        self.assertIn(("episode:S01E01 Folge 1", "session:s1"), edges)
        self.assertIn(("session:s1", "script:Folge 1 Person A"), edges)  # a take of any copy is a take of the family
        self.assertIn(("session:s1", "place:Harbour"), edges)
        self.assertNotIn("place:small_room", {n["id"] for n in g["nodes"]})  # room sound is no place
        sub = {n["id"]: n["sub"] for n in g["nodes"]}
        self.assertEqual((sub["episode:S01E01 Folge 1"], sub["episode:S1E3"]), ("mastered", "in edit"))  # only in the edit folder
        self.assertNotIn("episode:S1E1", sub)  # matched by its code, not drawn twice
        loose = {(x["type"], x["label"]) for x in g["gaps"]}
        self.assertEqual(loose, {("session", "voice memo"), ("script", "Folge 2"), ("document", "notes"),
                                 ("plan", "2026-11-01 Person C"), ("person", "Person C"), ("place", "Lighthouse"),
                                 ("place", "Town")})  # Person B owns a recorded copy; Person D is still ahead

    def test_page_is_safe(self):
        page = projectmap.html({"/x": dict(ARCHIVE["/rec/memo.m4a"], display_name="memo </script>")}, {})
        self.assertNotIn("memo </script>", page)
        self.assertIn("timeline.html", page)


if __name__ == "__main__":
    unittest.main()
