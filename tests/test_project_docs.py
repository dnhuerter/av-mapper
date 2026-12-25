import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from datetime import date  # noqa: E402

from project_docs import (build_index, classify, homes, match_by_name, match_plan, missed_recordings,  # noqa: E402
                          open_points, parse_freetext, parse_plan, plan_check, plan_question, production_memory, read_text,
                          script_setup, setup_check)
from report_mail import display_name  # noqa: E402

SOLO = ("SHOW (case, 2017)\nS01E05: Title\nCall-To-Action:\n"
        "Host A: Hey, before we start, a short note from me and Author B about the new season.\n"
        "Author B: Hi, this is Author B, the voice from off. You can support us now.\n"
        "Section 1: Opening\n" + "It is quiet in the courtroom when the witness speaks about that day. " * 20 +
        "\nMy name is Host and this is the show.\nCredits:\nArtikel: Some article\nArtikel: Another one\n")
from report_mail import mail_text, session_text  # noqa: E402

FIX = ROOT / "benchmarks" / "fixtures"


def index():
    return build_index([(p.name, read_text(p)) for p in sorted(FIX.iterdir())])


class ProjectDocsTest(unittest.TestCase):
    def test_classify_by_name_and_content(self):
        kinds = {d["name"]: d["kind"] for d in index()["documents"]}
        self.assertEqual(kinds, {"Produktionsplan.csv": "plan", "notes_week2.md": "plan",
                                 "Folge_12.txt": "script", "ideas.md": "outline"})
        self.assertEqual(classify("random.txt", "just a sentence"), "other")

    def test_parse_plan(self):
        e = parse_plan("Datum;Gäste;Moderation;Spuren\n07.11.26;Guest B;Host A;2\n")[0]
        self.assertEqual((e["date"], e["planned_tracks"], e["kind"]), ("2026-11-07", 2, "interview"))
        self.assertEqual(e["people"], [{"name": "Host A", "role": "host"}, {"name": "Guest B", "role": "guest"}])

    def test_missing_track_and_names(self):
        rep = {"file": "ZOOM0003_Tr1.WAV", "device": "ZOOM F6", "recorded_at": "2026-11-07T14:05:00",
               "content": "speech", "duration_s": 900.0, "session": {"kind": "single"}, "cut_off": False}
        check = plan_check([rep], match_plan([rep], index()["plan"]))
        self.assertEqual(check["missing"], [{"code": "missing_tracks", "planned": 2, "found": 1}])
        text = session_text([rep], {"episode_dir": "X"}, [""], lang="en", plan=check)
        self.assertIn("The ZOOM F6 files belong to the planned interview at Studio B: Host A's track (Tr1) is there", text)
        self.assertIn("Heads-up:\nThe interview was planned with 2 tracks, only 1 arrived", text)
        self.assertIsNone(match_plan([dict(rep, recorded_at="2026-12-01")], index()["plan"]))

    def test_freetext_plan_several_per_day(self):
        notes = ("Call notes\n- Episode 10 goes live on 05.03.2027\n"
                 "- Aufnahme Moderation Host A: 14.01.2027, 10 Uhr\n"
                 "- Interview with Guest B on 14.01.2027 at 15:30; ambience afterwards\n")
        plan = parse_freetext(notes)
        self.assertEqual([(e["date"], e["time"], e["kind"]) for e in plan],
                         [("2027-01-14", "10:00", "host"), ("2027-01-14", "15:30", "interview")])
        self.assertEqual(classify("call_notes.txt", notes), "plan")
        self.assertEqual(match_plan([{"recorded_at": "2027-01-14T15:10:00"}], plan)["kind"], "interview")
        self.assertEqual(match_plan([{"recorded_at": "2027-01-14T09:55:00"}], plan)["kind"], "host")

    def test_match_by_file_name(self):
        plan = parse_plan("Datum;Moderation;Gäste;Spuren\n02.02.2026;Noa;Kim;2\n09.02.2026;Noa;Lio;2\n")
        by_day = match_plan([{"file": "Interview 2.2.26.wav"}], plan)
        self.assertEqual(([p["name"] for p in by_day["people"]], by_day["matched_by"]), (["Noa", "Kim"], "file_name"))
        self.assertEqual(match_plan([{"file": "Interview Lio.wav"}], plan)["date"], "2026-02-09")
        self.assertIsNone(match_plan([{"file": "Interview Noa.wav"}], plan))  # host of both: ambiguous
        self.assertIsNone(match_plan([{"file": "Interview 3.3.26.wav"}], plan))  # date not in the plan
        # no year in the name: the plan's year, the time stamp picks among years; "Take 1.2" is a version, no date
        self.assertEqual(match_plan([{"file": "Aufnahme 2.2..wav"}], plan)["date"], "2026-02-02")
        self.assertEqual(match_plan([{"file": "Aufnahme 9.2. Lio.wav"}], plan)["date"], "2026-02-09")
        two_years = plan + parse_plan("Datum;Moderation;Gäste\n02.02.2027;Noa;Mo\n")
        self.assertIsNone(match_plan([{"file": "Aufnahme 2.2..wav"}], two_years))
        self.assertEqual(match_plan([{"file": "Aufnahme 2.2..wav", "recorded_at": "2027-02-02"}], two_years)["date"], "2027-02-02")
        self.assertEqual(plan_question([{"file": "Aufnahme 4.4..wav", "recorded_at": "2026-04-04"}], plan),
                         {"code": "plan_unknown_day", "day": "2026-04-04"})
        self.assertIsNone(match_plan([{"file": "Interview Take 1.2.wav"}], plan))
        # the metadata date is an export date with nothing planned: the name still decides
        self.assertEqual(match_plan([{"file": "Aufnahme 2.2.26.wav", "recorded_at": "2026-05-01"}], plan)["date"], "2026-02-02")
        self.assertEqual(plan_question([{"file": "Interview Noa.wav"}], plan),
                         {"code": "plan_ambiguous", "options": ["2026-02-02 Noa & Kim", "2026-02-09 Noa & Lio"],
                          "people": [["Noa", "Kim"], ["Noa", "Lio"]]})
        self.assertEqual(plan_question([{"file": "Aufnahme 3.3.26.wav"}], plan), {"code": "plan_unknown_day", "day": "2026-03-03"})
        self.assertIn("which one is it?", mail_text({"file": "x.wav", "tips": [plan_question([{"file": "Interview Noa.wav"}], plan)]},
                                                     {"episode_dir": "X"}, "", lang="en"))
        docs = [{"name": "Kim.txt", "setup": script_setup("Kim.txt", "Noa: Hello and welcome.\nKim: Thanks, glad to be here.\n")}]
        e = match_plan([{"file": "Interview Kim.wav"}], [], docs)
        self.assertEqual(({p["name"] for p in e["people"]}, e["matched_by"]), ({"Noa", "Kim"}, "script"))
        rep = {"file": "Interview Kim.wav", "content": "speech"}
        self.assertEqual(plan_check([rep], e)["missing"], [])  # two voices on one mic is fine without a plan

    def test_homes_from_script(self):
        text = ("Noa: Kim, 34, aus Leipzig, kennt den Hof seit Jahren.\nNoa: Lio lebt in Halle-Neustadt.\n"
                "Viele Grüße aus Berlin.\nKim aus dem Team sagt Hallo.\nMo lives in Leeds.\n")
        self.assertEqual({k: v for k, v in homes(text).items() if k in ("Kim", "Lio", "Mo")},
                         {"Kim": "Leipzig", "Lio": "Halle-Neustadt", "Mo": "Leeds"})
        idx = build_index([("Skript Folge 3.txt", "Noa: Heute mit Kim aus Leipzig.\nKim: Hallo!\n")])
        self.assertEqual(idx["homes"]["Kim"], "Leipzig")

    def test_voice_register_and_place(self):
        plan = parse_plan("Datum;Ort;Moderation;Gäste\n02.02.2026;Garten;Noa;Frau Kim\n02.02.2026;Studio;Noa;Herr Lio\n")
        self.assertEqual(plan[0]["people"][1], {"name": "Kim", "role": "guest", "register": "high"})
        low = {"file": "Interview 2.2.26.wav", "content": "speech", "_voices": [{"vec": [1.0], "pitch_hz": 110.0}]}
        self.assertEqual(match_plan([low], plan)["people"][1]["name"], "Lio")  # two interviews that day: the voice decides
        tracks = [dict(low, file="Tr1.wav"), {"file": "Tr2.wav", "content": "speech", "_voices": [{"vec": [0.0, 1.0], "pitch_hz": 210.0}]}]
        names = plan_check(tracks, dict(plan[0], people=[{"name": "Noa", "role": "host"}, plan[0]["people"][1]]))["names"]
        self.assertEqual((names["Tr2.wav"]["name"], names["Tr2.wav"]["by"]), ("Kim", "register"))
        atmo = {"file": "ZOOM0009_TrLR.WAV", "content": "ambience", "sounds": [("Bird vocalization, bird call, bird song", 0.4)]}
        e = match_plan([atmo], plan)
        self.assertEqual((e["location"], e["matched_by"]), ("Garten", "place"))
        self.assertEqual(match_plan([dict(atmo, recorded_at="2026-02-02")], plan)["location"], "Garten")  # same day: place decides

    def test_device_type_fits_the_appointment(self):
        plan = parse_plan("Datum;Ort;Art;Gäste\n02.02.2026;Studio A;Interview;Kim\n02.02.2026;Garten;Interview;Lio\n"
                          "02.02.2026;Handy;Sprachmemo;Noa\n")
        name = "Interview 2.2.26.wav"
        self.assertEqual(match_plan([{"file": name, "source_type": "field_recorder"}], plan)["location"], "Garten")
        self.assertEqual(match_plan([{"file": name, "source_type": "studio"}], plan)["location"], "Studio A")
        self.assertEqual(match_plan([{"file": name, "source_type": "voice_memo"}], plan)["location"], "Handy")
        self.assertIsNone(match_plan([{"file": name, "source_type": "unknown"}], plan))  # no clue: asked in the mail

    def test_missed_recording(self):
        plan = parse_freetext("Aufnahme 14.01.2027 10 Uhr\nInterview 14.01.2027 15:30\nInterview 20.01.2027 11:00")
        today = date(2027, 1, 16)
        missed = missed_recordings(plan, ["2027-01-14T10:05:00"], [], today)
        self.assertEqual([(e["date"], e["time"]) for e in missed], [("2027-01-14", "15:30")])
        self.assertEqual(missed_recordings(plan, [], ["2027-01-15T08:00:00Z"], today), [])  # uploaded, not analysed yet
        self.assertEqual(missed_recordings(plan, [], [], date(2027, 3, 1)), [])  # too old, stays quiet

    def test_solo_setup_from_script_and_folder(self):
        setup = script_setup("Scripts for Host A (ready to record)/S01E05.txt", SOLO)
        self.assertEqual((setup["format"], setup["host"], setup["expected_speakers"], setup["ready"]),
                         ("solo", "Host", 1, True))
        self.assertEqual([v["name"] for v in setup["voices"]], ["Host", "Host A", "Author B"])  # no "Artikel"
        idx = build_index([("Scripts for Host A (ready to record)/S01E05.txt", SOLO)])
        self.assertEqual(idx["setup"]["format"], "solo")
        rep = {"file": "take1.wav", "content": "speech", "source_type": "studio"}
        check = setup_check([rep], idx["setup"])
        self.assertEqual(check["kind"], "host")
        self.assertEqual(display_name(rep, check["names"]["take1.wav"], lang="en"), "Host, voice track, studio")
        self.assertEqual(setup_check([rep, dict(rep, file="take2.wav")], idx["setup"])["names"], {})
        self.assertEqual(check["names"]["take1.wav"]["by"], "deduced")  # a solo take teaches the host's voice
        # two tracks: only the one whose voice is the known host gets the name
        two = [dict(rep, _voices=[{"vec": [0.0, 1.0]}]), dict(rep, file="take2.wav", _voices=[{"vec": [1.0, 0.0]}])]
        names = setup_check(two, idx["setup"], {"Host": {"vec": [1.0, 0.0], "n": 2}})["names"]
        self.assertEqual(list(names), ["take2.wav"])

    def test_dialogue_setup(self):
        text = "\n".join(f"Host A: line {i} with a few more words\nGuest B: answer {i} with words" for i in range(6))
        setup = script_setup("ep.txt", text)
        self.assertEqual((setup["format"], setup["expected_speakers"]), ("dialogue", 2))
        self.assertEqual(setup_check([{"file": "x", "content": "speech"}], setup), {})

    def test_production_memory_without_a_plan(self):
        notes = "To-dos\nHost: Host A\nProduktion: Producer P\nGäste: Guest K, Lio\nOrt: Harbour\n"
        script = ("Section 1: Opening\n" + "Host A: welcome everybody to the harbour story tonight\n" * 3
                  + "Section 2: Closing\n" + "Guest K: goodbye from the lighthouse keeper family\n" * 3)
        idx = build_index([("todo.md", notes), ("Scripts/SHO S01 E05 Story.txt", script)])
        archive = {"a.wav": {"recorded_at": "2026-11-20T10:00:00", "session": "s1", "people": ["Host A"],
                             "script": "SHO S01 E05 Story.txt", "transcript": "welcome everybody to the harbour story tonight"}}
        mem = production_memory(idx, {"Host A": {"role": "host"}}, archive)
        self.assertEqual(mem["name"]["name"], "SHO")
        self.assertEqual(mem["people"]["Producer P"], {"role": "producer", "source": "todo.md", "confidence": 0.8})
        self.assertEqual(mem["people"]["Host A"]["source"], "recordings")
        self.assertIn("Harbour", mem["places"])
        self.assertEqual(mem["timeline"][0]["status"], "recorded")
        self.assertEqual([p["code"] for p in mem["open"]], ["script_missing_voice", "script_missing_section"])
        self.assertEqual(mem["open"][0]["name"], "Guest K")
        # each point only once, at most 3
        self.assertEqual(open_points(mem, {mem["open"][0]["key"]}), mem["open"][1:])
        # "Interview Guest L" finds host and guest without a plan
        self.assertIsNone(match_by_name([{"file": "Aufnahme 2.2..wav"}], mem["entries"]))  # day without year, entries without a date
        hit = match_by_name([{"file": "Interview Lio.wav"}], mem["entries"])
        self.assertEqual([p["name"] for p in hit["people"]], ["Host A", "Lio"])

    def test_reply_marks_plan_entry_recorded(self):
        idx = build_index([("plan.csv", "Datum;Moderation;Gäste\n07.11.2026;Host A;Guest B\n")])
        self.assertEqual(production_memory(idx, {}, {})["timeline"][0]["status"], "planned")
        archive = {"x.wav": {"plan": "2026-11-07 Host A & Guest B"}}  # a mail reply picked this entry
        self.assertEqual(production_memory(idx, {}, archive)["timeline"][0]["status"], "recorded")

    def test_real_plan_wins_and_conflict_is_flagged(self):
        plan = "Datum;Moderation;Gäste\n07.11.2026;Host A;Guest B\n"
        idx = build_index([("Produktionsplan.csv", plan), ("mail.txt", "Host: Guest B\n")])
        mem = production_memory(idx, {}, {})
        self.assertEqual(mem["people"]["Guest B"]["role"], "guest")
        self.assertEqual([(p["code"], p["seen"]) for p in mem["open"]], [("plan_conflict", "host")])
        self.assertEqual(mem["timeline"][0]["status"], "planned")
        self.assertEqual(mem["entries"], [])  # plan people need no derived entries


    def test_folders_per_person_and_script_copies(self):
        # an editor's layout: one folder per person, the same script copied for each with its own feedback
        script = "Host A: Welcome back to the show.\n" + "The witness remembers the cold morning in the courtroom. " * 10
        idx = build_index([("Skripte Person A/E01 Version Person A.txt", script),
                           ("Skripte Person B/E01 for host.txt", script + "Host A: One more line here.\n"),
                           ("Skripte Person C/Cutter copy.txt", script),
                           ("Skripte Person C/E02 other.txt", "Host A: A different episode entirely.\n" + "Bees fly over meadows. " * 10),
                           ("Skripte alt/E00.txt", "Host A: Old pilot about something else.\n" + "Rain falls on rooftops. " * 10),
                           ("Team.txt", "Host: Person B\nRedaktion: Person A\n")])
        self.assertEqual(idx["folders"]["Skripte Person B"], {"person": "Person B", "kind": "scripts"})
        self.assertNotIn("Skripte alt", idx["folders"])  # "old" is no person
        fam = idx["families"]
        self.assertEqual(len(fam), 1)
        self.assertEqual([c["owner"] for c in fam[0]["copies"]], ["Person A", "Person B", "Person C"])
        mem = production_memory(idx, {}, {"/r/take.wav": {"script": "Cutter copy.txt", "people": []}})
        e01 = [s for s in mem["scripts"] if s["versions"]]
        self.assertEqual(len(e01), 1)  # three copies, one script
        self.assertEqual(e01[0]["takes"], 1)  # a take of any copy counts
        self.assertEqual({v["owner"]: v["role"] for v in e01[0]["versions"]},
                         {"Person A": "producer", "Person B": "host", "Person C": None})
        self.assertIn("Person C", mem["people"])  # known from the folder alone

if __name__ == "__main__":
    unittest.main()
