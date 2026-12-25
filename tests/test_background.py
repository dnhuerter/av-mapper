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

        def one(_command, env, **_):
            self.assertEqual((env["AVMAPPER_SHARE_AAF"], env["AVMAPPER_CACHE_DIR"]), ("0", str(self.cache)))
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
        self.assertEqual((title, text), ("[avmapper · Project] Your project is transcribed", "2 of 2 recordings are transcribed."))
        c.send_email.assert_called_once_with(title, text + "\n")
        background.notify_macos.assert_called_once()

    def test_pace_leaves_out_the_night(self):
        items = [{"id": f"file:{n}"} for n in range(5)]
        folder = self.cache / "transcripts/by-id"
        folder.mkdir(parents=True)
        self.assertEqual(background.pace(self.cache, items), {"heard": 0})
        for item, finished in zip(items, (1000, 1100, 1200, 40000)):  # the last one is not transcribed yet
            f = folder / f"{c.recording_key(item['id'])}.segments.json"
            f.write_text(json.dumps([{"start": 0, "end": 800, "text": "Hello."}]))
            background.os.utime(f, (finished, finished))
        self.assertEqual(background.pace(self.cache, items), {"heard": 3200, "speed": 8})

    def test_gives_up_when_it_gets_no_further_and_says_so(self):
        title, text = self.runs(["a.wav"], ["a.wav"], ["a.wav"])
        self.assertIn("Not finished", title)
        self.assertIn("1 of 2", text)

    def test_unplugged_drive_is_not_a_finished_folder(self):
        away = self.base / "away"

        def one(*_, **__):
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

        def one(_command, env, **_):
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

    def test_start_refuses_without_transcription(self):
        with mock.patch.object(c, "WHISPER_VENV_PYTHON", self.base / "none"), self.assertRaises(SystemExit):
            background.start(self.project, self.project)


if __name__ == "__main__":
    unittest.main()
