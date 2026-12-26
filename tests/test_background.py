import json
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import background  # noqa: E402
import check_new_recordings as c  # noqa: E402
import report_mail  # noqa: E402


class BackgroundTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.project = self.base / "Project"
        self.project.mkdir()
        for name in ("a.wav", "b.wav"):
            (self.project / name).touch()  # just written, like a copy that is still running
        for target, name, value in ((background, "FOLDERS", self.base / "folders"), (background, "AGENTS", self.base / "agents"),
                                    (background, "EDITS", self.base / "edit"), (background.time, "sleep", mock.Mock()),
                                    (background.subprocess, "Popen", mock.Mock()), (background, "notify_macos", mock.Mock()), (c, "send_email", mock.Mock())):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        environment = mock.patch.dict(background.os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        self.key = background.folder_key(self.project, self.project)
        self.cache = background.FOLDERS / self.key
        self.plist = background.AGENTS / f"com.avmapper.folder.{self.key}.plist"
        self.plist.parent.mkdir()
        self.plist.touch()

    def runs(self, *rounds):
        """Each round: the recordings indexed so far, after that run. None: the run stopped."""
        todo = list(rounds)

        def one(command, env=None, **_):
            if command[0] == "launchctl":
                return CompletedProcess([], 0)
            self.assertEqual((env["AVMAPPER_SHARE_AAF"], env["AVMAPPER_CACHE_DIR"]), ("0", str(self.cache)))
            self.assertEqual(env["PYTHONUNBUFFERED"], "1")
            names = todo.pop(0)
            if names is None:
                return CompletedProcess([], 1)
            ids = [f"file:{self.project / n}" for n in names]
            (self.cache / "transcripts/by-id").mkdir(parents=True, exist_ok=True)
            for i in ids:
                (self.cache / "transcripts/by-id" / f"{c.recording_key(i)}.segments.json").write_text("[]")
            (self.cache / "seen_recordings.json").write_text(json.dumps({"seen_ids": ids}))
            return CompletedProcess([], 0)
        with mock.patch.object(background.subprocess, "run", one):
            background.run(self.project, self.project)
        self.assertEqual(todo, [])
        self.assertFalse(self.plist.exists())
        return background.notify_macos.call_args.args

    def test_goes_on_until_the_whole_folder_is_done(self):
        title, text = self.runs([], None, ["a.wav"], ["a.wav", "b.wav"])
        self.assertEqual((title, text), ("[takemap · Project] Your project is transcribed", "2 of 2 recordings are transcribed."))
        c.send_email.assert_called_once_with(title, text + "\n")
        background.notify_macos.assert_called_once()

    def test_pace_leaves_out_the_night(self):
        items = [{"id": f"file:{n}"} for n in range(5)]
        folder = self.cache / "transcripts/by-id"
        folder.mkdir(parents=True)
        background.os.utime(self.plist, (900, 900))
        with mock.patch.object(background.time, "time", return_value=960):  # the first recording is in work
            self.assertEqual(background.pace(self.cache, items), {"heard": 0, "since": 60})
        for item, finished in zip(items, (1000, 1100, 1200, 40000)):  # the last one is not transcribed yet
            f = folder / f"{c.recording_key(item['id'])}.segments.json"
            f.write_text(json.dumps([{"start": 0, "end": 800, "text": "Hello."}]))
            background.os.utime(f, (finished, finished))
        with mock.patch.object(background.time, "time", return_value=40030):
            self.assertEqual(background.pace(self.cache, items), {"heard": 3200, "speed": 8, "since": 30})

    def test_step_after_the_transcripts(self):
        """The app only said "Sorting recordings" for hours, without a number."""
        items = [{"id": f"file:{n}"} for n in range(4)]
        for folder in ("transcripts/by-id", "pending_analysis"):
            (self.cache / folder).mkdir(parents=True)
        for item in items:
            (self.cache / f"transcripts/by-id/{c.recording_key(item['id'])}.segments.json").write_text(
                json.dumps([{"start": 0, "end": 800, "text": "Hello."}]))
        log = self.cache / "run.log"

        def step(line):
            with log.open("a") as f:
                f.write(line + "\nWarning: anything\n")
            with mock.patch.object(background.time, "time", return_value=1130):
                return background.step(self.cache, items)
        self.assertEqual(background.step(self.cache, items), {})
        self.assertEqual(step("Document 3/9: Plan"), {"name": "documents", "done": 2, "total": 9})
        self.assertEqual(step("Recording 1/4: a.wav"), {"name": "sound", "done": 0, "total": 4})
        for item, finished in zip(items, (1000, 1100)):
            f = self.cache / f"pending_analysis/{c.recording_key(item['id'])}.json"
            f.write_text("{}")
            background.os.utime(f, (finished, finished))
        self.assertEqual(step("Recording 3/4: c.wav"), {"name": "sound", "done": 2, "total": 4, "heard": 1600, "seconds": 3200,
                                                        "speed": 8, "since": 30})
        self.assertEqual(step("Recording 1/4: a.wav"), {"name": "sound", "done": 0, "total": 4})  # started over
        self.assertEqual(step("Sorting 4 recordings"), {"name": "sorting", "total": 4})
        self.assertEqual(step("Transcript 1/1: new.wav"), {})

    def test_gives_up_when_it_gets_no_further_and_says_so(self):
        title, text = self.runs(["a.wav"], ["a.wav"], ["a.wav"])
        self.assertIn("Not finished", title)
        self.assertIn("1 of 2", text)

    def test_unplugged_drive_is_not_a_finished_folder(self):
        away = self.base / "away"

        def one(command, **_):
            if command[0] == "launchctl":
                return CompletedProcess([], 0)
            if not away.exists():
                self.project.rename(away)  # unplugged during the first run
            else:
                self.cache.mkdir(parents=True, exist_ok=True)
                ids = [f"file:{self.project / n}" for n in ("a.wav", "b.wav")]
                (self.cache / "seen_recordings.json").write_text(json.dumps({"seen_ids": ids}))
            return CompletedProcess([], 0)

        def plug_in(_):
            self.project.mkdir()
            for name in ("a.wav", "b.wav"):
                (self.project / name).touch()
        background.time.sleep.side_effect = plug_in
        with mock.patch.object(background.subprocess, "run", one):
            background.run(self.project, self.project)
        background.time.sleep.assert_called_once_with(60)
        title, text = background.notify_macos.call_args.args
        self.assertIn("is transcribed", title)
        self.assertIn("2 recordings could not be transcribed", text)

    def test_mail_says_why_transcripts_are_missing_after_a_crash(self):
        for lang, words in (("en", "sorting them stopped"), ("de", "beim Zuordnen gab es einen Fehler")):
            self.assertIn(words, report_mail.folder_text("Show", 3, 3, 3, True, lang)[1])
            self.assertNotIn(words, report_mail.folder_text("Show", 3, 2, 1, True, lang)[1])

    def test_new_recordings_start_a_finished_folder_again(self):
        self.runs(["a.wav"], ["a.wav"], ["a.wav"])  # b.wav is damaged
        self.assertTrue((background.AGENTS / "com.avmapper.folders.plist").exists())
        with mock.patch.object(background, "start") as start:
            background.watch()
            start.assert_not_called()  # b.wav was announced already
            (self.project / "c.wav").touch()
            background.watch()
            start.assert_called_once_with(self.project, self.project)
            self.plist.touch()  # at work now
            background.watch()
            start.assert_called_once()

    def test_folder_name_may_end_with_a_space(self):
        """The run looked for a folder without the space and found no recording, while the app counted them all."""
        folder = self.base / "Talk "
        folder.mkdir()
        setting = background.settings(folder, folder, self.cache, self.base, "Talk")["AVMAPPER_SOURCES"]
        self.assertEqual(background.sources.folders(setting), [str(folder)])
        self.assertEqual(background.sources.folders(f" {self.project} ;{folder}"), [str(self.project), str(folder)])

    def test_start_leaves_a_job_that_survives_a_restart(self):
        import plistlib
        with mock.patch.object(c, "WHISPER_VENV_PYTHON", self.project), \
                mock.patch.object(background.subprocess, "run") as launchctl:
            background.start(self.project, self.project)
        job = plistlib.loads(self.plist.read_bytes())
        self.assertTrue(job["RunAtLoad"])
        self.assertEqual(job["ProgramArguments"][-3:], ["--run", str(self.project), str(self.project)])
        self.assertEqual([x.args[0][1] for x in launchctl.call_args_list], ["bootstrap", "kickstart"])

    def test_takes_ffmpeg_and_the_mail_password_from_the_daily_job(self):
        import plistlib
        (background.AGENTS / "com.avmapper.checkrecordings.plist").write_bytes(plistlib.dumps(
            {"EnvironmentVariables": {"AVMAPPER_FFMPEG": "/tools/ffmpeg", "AVMAPPER_EMAIL_PASSWORD": "example",
                                      "AVMAPPER_SCHNITT_DIR": "/show"}}))
        seen = []

        def one(command, env=None, **_):
            if command[0] == "launchctl":
                return CompletedProcess([], 0)
            seen.append(env)
            return CompletedProcess([], 1)
        with mock.patch.object(background.subprocess, "run", one):
            background.run(self.project, self.project)
        self.assertEqual((seen[0]["AVMAPPER_FFMPEG"], seen[0]["AVMAPPER_EMAIL_PASSWORD"]), ("/tools/ffmpeg", ""))
        self.assertEqual(background.os.environ["AVMAPPER_EMAIL_PASSWORD"], "example")
        self.assertNotIn("AVMAPPER_SCHNITT_DIR", background.os.environ)

    def test_status_for_the_app(self):
        state = background.status(self.project, self.project)
        self.assertEqual((state["active"], state["indexed"], state["done"], state["total"]), (True, False, 0, 2))
        self.runs(["a.wav", "b.wav"])
        (self.cache / "archive_index.json").write_text("{}")
        state = background.status(self.project, self.project)
        self.assertEqual((state["active"], state["indexed"], state["done"], state["total"]), (False, True, 2, 2))

    def test_stop_ends_the_job_for_good(self):
        with mock.patch.object(background.subprocess, "run") as launchctl:
            background.stop(self.project, self.project)
        self.assertFalse(self.plist.exists())
        self.assertEqual(launchctl.call_args.args[0][1], "bootout")
        self.assertTrue(launchctl.call_args.args[0][2].endswith(f"com.avmapper.folder.{self.key}"))

    def drive(self, sizes):
        """A Drive folder read through the real walk, batch, download and release. Returns what was on the Mac per run."""
        import local_copies
        folder = Path("drive:made-up-folder")
        cache = background.FOLDERS / background.folder_key(folder, folder)
        cache.mkdir(parents=True)
        (cache / "drive_folder.json").write_text('{"name": "Show"}')
        files = [{"id": n, "name": n, "size": str(s)} for n, s in sizes.items()]
        on_mac = []

        def one(command, env=None, **_):
            if command[0] == "launchctl":
                return CompletedProcess([], 0)
            self.assertEqual((env["AVMAPPER_SHARED_FOLDER_ID"], env["AVMAPPER_TEMPORARY_COPIES"], env["AVMAPPER_LOCAL_ONLY"]),
                             ("made-up-folder", "1", ""))
            state = c.read_json(cache / "seen_recordings.json", {"seen_ids": []})
            todo = local_copies.batch([f for f in files if f["id"] not in state["seen_ids"]], {}, self.base)
            for f in todo:
                copy = cache / "downloads/by-id" / c.recording_key(f["id"]) / f["name"]
                copy.parent.mkdir(parents=True)
                copy.touch()
                c.link_original(Path(env["AVMAPPER_SCHNITT_DIR"]) / "1 Recordings", copy, f["name"])
            on_mac.append(sorted(p.name for p in (cache / "downloads/by-id").glob("*/*")))
            state["seen_ids"] += [f["id"] for f in todo]
            (cache / "seen_recordings.json").write_text(json.dumps(state))
            return CompletedProcess([], 0)
        with mock.patch.multiple(local_copies, TEMPORARY=True, BATCH=10, RESERVE=0), \
                mock.patch.object(local_copies.shutil, "disk_usage", return_value=mock.Mock(free=30)), \
                mock.patch.object(c, "get_drive_service"), mock.patch.object(c, "list_files", return_value=files), \
                mock.patch.object(background.subprocess, "run", one):
            background.run(folder, folder)
        self.assertEqual([p for p in self.base.rglob("*") if p.is_symlink() or p.name in sizes and p.parent != self.project], [])
        return on_mac, background.status(folder, folder)

    def test_drive_folder_never_fills_the_mac(self):
        on_mac, state = self.drive({"zoom0001_Tr1.wav": 4, "zoom0001_Tr2.wav": 4, "zoom0002_Tr1.wav": 4, "zoom0002_Tr2.wav": 4,
                                    "zoom0003.mov": 25, "notes.txt": 1})
        self.assertEqual(on_mac[1:], [["zoom0002_Tr1.wav", "zoom0002_Tr2.wav"], ["zoom0003.mov"]])
        self.assertEqual(state["total"], 5)

    def test_drive_file_that_does_not_fit_stays_open(self):
        on_mac, _ = self.drive({"a.wav": 4, "huge.wav": 99})
        self.assertEqual(on_mac, [["a.wav"], [], []])
        self.assertIn("Not finished", background.notify_macos.call_args.args[0])

    def test_drive_offline_waits_and_lost_access_keeps_the_last_list(self):
        listing = self.base / "list.json"
        listing.write_text('{"name": "Show", "recordings": [{"id": "a"}]}')
        with mock.patch.object(c, "get_drive_service"), mock.patch.object(c, "walk", side_effect=OSError):
            self.assertIsNone(background.drive_recordings("x", listing))
        gone = c.HttpError(mock.Mock(status=404, reason="gone"), b"")
        with mock.patch.object(c, "get_drive_service"), mock.patch.object(c, "walk", side_effect=gone):
            self.assertEqual(background.drive_recordings("x", listing), [{"id": "a"}])

    def test_drive_folder_counts_right_after_the_start(self):
        folder = Path("drive:made-up-folder")
        with mock.patch.object(c, "WHISPER_VENV_PYTHON", self.project), mock.patch.object(background.subprocess, "run"), \
                mock.patch.object(background, "drive_name", return_value="Show"), mock.patch.object(c, "get_drive_service"), \
                mock.patch.object(c, "list_files", return_value=[{"id": "a", "name": "a.wav"}, {"id": "b", "name": "b.txt"}]):
            background.start(folder, folder)
        state = background.status(folder, folder)
        self.assertEqual((state["active"], state["total"], state["done"]), (True, 1, 0))

    def test_documents_on_drive_with_recordings_on_the_mac(self):
        """Waits while Drive is away, reads the recordings where they are and the documents from Drive."""
        documents, seen = Path("drive:made-up-folder"), []
        cache = background.FOLDERS / background.folder_key(self.project, documents)

        def one(command, env=None, **_):
            if command[0] != "launchctl":
                seen.append(env)
                cache.mkdir(parents=True, exist_ok=True)
                ids = [f"file:{self.project / n}" for n in ("a.wav", "b.wav")]
                (cache / "seen_recordings.json").write_text(json.dumps({"seen_ids": ids}))
            return CompletedProcess([], 0)
        with mock.patch.object(c, "get_drive_service"), mock.patch.object(c, "walk", side_effect=[OSError, []]), \
                mock.patch.object(background.subprocess, "run", one):
            background.run(self.project, documents)
        background.time.sleep.assert_called_once_with(60)
        env = seen[0]
        self.assertEqual((env["AVMAPPER_LOCAL_ONLY"], env["AVMAPPER_DRIVE_DOCUMENTS"], env["AVMAPPER_SOURCES"], env["AVMAPPER_PROJECT_DIR"]),
                         ("1", "made-up-folder", str(self.project), str(self.project)))
        self.assertNotIn("AVMAPPER_TEMPORARY_COPIES", env)
        self.assertEqual(background.status(self.project, documents)["total"], 2)

    def test_drive_folder_without_access_is_refused_at_the_start(self):
        folder = Path("drive:made-up-folder")
        with mock.patch.object(c, "WHISPER_VENV_PYTHON", self.project), mock.patch.object(c, "KEY_FILE", self.base / "none"), \
                mock.patch.object(background.subprocess, "run") as launchctl, self.assertRaises(SystemExit) as stopped:
            background.start(folder, folder)
        self.assertIn("Share it with", str(stopped.exception))
        launchctl.assert_not_called()

    def test_start_refuses_without_transcription(self):
        with mock.patch.object(c, "WHISPER_VENV_PYTHON", self.base / "none"), self.assertRaises(SystemExit):
            background.start(self.project, self.project)


if __name__ == "__main__":
    unittest.main()
