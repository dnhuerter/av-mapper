import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_new_recordings as scan  # noqa: E402
from detection import match_script, parse_name  # noqa: E402
from report_mail import mail_text  # noqa: E402


TAKE = "ABC s2e7_Glu\u0308ck am Meer_Teil1.wav"
SCRIPT = "Kopie von ABC!_S02E07 (Pilot) Glück am Meer"


class ScriptLinkTest(unittest.TestCase):
    def test_copy_and_macos_filename(self):
        for name in (SCRIPT, "Copy of ABC!_S02_E07 Sea", "ABC! S2E7 Story"):
            match = match_script(TAKE, [{"name": name}])
            self.assertEqual(match["reason"]["code"], "episode_code")
        self.assertEqual(parse_name(TAKE)["addition"], "part")
        self.assertEqual(parse_name(TAKE)["title"], "Glück am Meer")

    def test_prefixed_take_and_transcript_similarity(self):
        parts = parse_name("07_ABC_S2E7_Voice.wav")
        self.assertEqual(parts["code"], "ABC S02 E07")
        rep = {"file": TAKE, "name_parts": parts, "script": SCRIPT, "script_fidelity": 0.8}
        text = mail_text(rep, {}, "", "de")
        self.assertIn("Textähnlichkeit mit dem Transkript 80%", text)
        self.assertNotIn("folgt ihm", text)

    def test_conflicting_episode_or_series_never_wins_on_title(self):
        for name in ("ABC S2E8 Glück am Meer Teil1", "DEF S2E7 Glück am Meer Teil1"):
            self.assertIsNone(match_script(TAKE, [{"name": name}])["script"])

    def test_episode_number_without_show_code(self):
        def found(take, *names):
            return (match_script(take, [{"name": n} for n in names])["script"] or {}).get("name")
        for take, wrong in (("Folge 13.wav", "Folge 12 Der Hafen"), ("S05E04 Host.wav", "S05E05 Host"),
                            ("S5E4 Interview.wav", "S5E5 Interview"), ("Ep 3 Berlin.wav", "Ep 4 Berlin"),
                            ("Staffel 1 Folge 4 Berlin.wav", "S02E04 Berlin")):
            self.assertIsNone(found(take, wrong), take)
        for take in ("S5E4.wav", "s05_e04_Host.wav", "Folge 4.wav", "Folge_4_Host.wav", "Ep04.wav", "E04 Host.wav",
                     "Staffel 5 Folge 4.wav", "Season 5 Episode 4.wav"):
            self.assertEqual(found(take, "SHOW_S05_E04_Hafen", "SHOW_S05_E05_Wald"), "SHOW_S05_E04_Hafen", take)
        self.assertIsNone(found("Folge 4.wav", "S04E04 Meer", "S05E04 Hafen"))  # season unknown: ask, never guess
        self.assertIsNone(found("ZOOM0004_Tr1.WAV", "Folge 4 Hafen"))

    def test_identical_priority_copies_remain_ambiguous(self):
        scripts = [{"name": SCRIPT, "id": i} for i in ("one", "two")]
        self.assertEqual(match_script(TAKE, scripts)["reason"]["code"], "tie")

    def test_project_fallback_requires_the_same_code(self):
        self.assertIsNone(match_script("Night.wav", [{"name": "Night.txt", "project_only": True}])["script"])

    def test_drive_project_scripts_and_ready_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = [{"name": SCRIPT, "folder": "Skripte/Aufnahmebereit/", "id": "ready"},
                    {"name": "ABC!_S02E07 Glück am Meer", "folder": "Skripte/", "id": "work"},
                    {"name": "Calendar", "folder": "Plans/", "id": "plan"}]
            for doc in docs:
                doc["mimeType"] = "application/vnd.google-apps.document"
            service = mock.Mock()
            service.files.return_value.export.return_value.execute.return_value = b"Some narrative text."
            scripts = [dict(docs[1], folder="")]
            with mock.patch.multiple(scan, PROJECT_FOLDER_ID="project", PROJECT_DIR="", CACHE_DIR=Path(tmp),
                                     WORKSPACE_DIR="", ARCHIVE_INDEX=Path(tmp)/"empty", SHARED_FOLDER_ID=""), \
                    mock.patch.object(scan, "walk", return_value=docs), \
                    mock.patch.object(scan.releases, "plan", return_value=[]):
                scan.load_context(service, scripts, [], [])
            self.assertEqual(sorted(s["id"] for s in scripts), ["ready", "work"])
            self.assertEqual(match_script(TAKE, scripts)["script"]["id"], "ready")

    def test_email_explains_episode_when_script_missing(self):
        rep = {"file": TAKE, "name_parts": parse_name(TAKE), "content": "speech", "reason": {"code": "no_match"}}
        text = mail_text(rep, {}, "", "de")
        self.assertIn("Staffel 2, Folge 7", text)
        self.assertIn("Teil 1", text)
        self.assertNotIn("kein Skriptname passt", text)
        self.assertIn("Season 2, episode 7", mail_text(rep, {}, "", "en"))
