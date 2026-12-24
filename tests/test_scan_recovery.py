"""Crash recovery must not lose tracks, re-export edits or reset older state."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_new_recordings as scan


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cache = root / "cache"
        self.enterContext(patch.multiple(
            scan, LOCAL_ONLY=True, CACHE_DIR=cache, STATE_FILE=root / "seen.json", ARCHIVE_INDEX=cache / "index.json",
            TIMELINE=cache / "timeline.html", DAW="reaper", SCHNITT_DIR=root, EDIT_DIR=root / "edit",
            RECORDINGS_LINKS_DIR=root / "links", PROJECT_DIR="", PROJECT_FOLDER_ID="", WORKSPACE_DIR="",
            RECORDINGS_DIR="", SHARE_AAF=False))
        self.old = {"seen_ids": ["older"], "memory_told": ["existing"]}
        scan.save_seen_state(self.old)
        self.audio = root / "take.wav"
        self.audio.write_bytes(b"untouched")
        self.items = [{"id": "new", "name": self.audio.name, "path": self.audio},
                      {"id": "offline", "name": "video.mp4"}]
        self.enterContext(patch.object(scan, "gather_sources", return_value=(self.items, [], {})))
        self.enterContext(patch.object(scan.releases, "plan", return_value={}))
        self.enterContext(patch.object(scan, "send_heads_ups", return_value=[]))
        self.enterContext(patch.object(scan, "transcribe_with_segments", return_value=[]))
        self.enterContext(patch.object(scan, "report"))
        self.enterContext(patch("problems.notify_macos"))
        self.mail = self.enterContext(patch.object(scan, "send_email", return_value=True))
        self.described = self.enterContext(patch.object(scan, "describe", side_effect=lambda *args: {
            "_script": None, "file": "take.wav", "name_parts": scan.parse_name("take.wav"),
            "source_type": "studio", "duration_s": 1, "recorded_at": "2026-11-01T10:00:00"}))

    def assert_complete(self):
        self.assertEqual(scan.load_seen_state(), dict(self.old, seen_ids=["new", "older"]))
        archive = json.loads(scan.ARCHIVE_INDEX.read_text())
        self.assertEqual(list(archive), [str(self.audio)])
        self.assertTrue(scan.TIMELINE.exists())
        self.assertEqual(self.audio.read_bytes(), b"untouched")
        self.assertEqual(len(list(scan.EDIT_DIR.rglob("*.rpp"))), 1)
        self.assertEqual(len(list(scan.EDIT_DIR.rglob("avmapper_report*.json"))), 1)
        self.assertFalse(list((scan.CACHE_DIR / "pending_edits").glob("*.json")))

    def test_interruption_before_session_assignment_retries(self):
        with patch.object(scan, "assign_sessions", side_effect=RuntimeError("stop")):
            with self.assertRaises(RuntimeError):
                scan.main()
        self.assertEqual(scan.load_seen_state(), self.old)
        scan.main()
        self.assert_complete()

    def test_failed_index_write_preserves_old_index_and_existing_edit(self):
        scan.ARCHIVE_INDEX.parent.mkdir()
        scan.ARCHIVE_INDEX.write_text("{}")
        replace = scan.os.replace

        def fail_index(src, dest):
            if dest == scan.ARCHIVE_INDEX:
                raise OSError("disk full")
            replace(src, dest)

        with patch("storage.os.replace", side_effect=fail_index):
            with self.assertRaisesRegex(OSError, "disk full"):
                scan.main()
        self.assertEqual(scan.load_seen_state(), self.old)
        self.assertEqual(scan.ARCHIVE_INDEX.read_text(), "{}")
        edit, = scan.EDIT_DIR.rglob("*.rpp")
        edit.write_text("editor changes")
        scan.main()
        self.assert_complete()
        self.assertEqual(edit.read_text(), "editor changes")

    def test_interrupted_export_resumes_in_same_folder(self):
        with patch.object(scan.daw, "write", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                scan.main()
        self.assertEqual(scan.load_seen_state(), self.old)
        folder, = scan.EDIT_DIR.iterdir()
        scan.main()
        self.assertEqual(list(scan.EDIT_DIR.iterdir()), [folder])
        self.assert_complete()

    def test_timeline_failure_leaves_recording_pending(self):
        with patch.object(scan.timeline, "html", side_effect=RuntimeError("stop")):
            with self.assertRaises(RuntimeError):
                scan.main()
        self.assertFalse(scan.ARCHIVE_INDEX.exists())
        self.assertEqual(scan.load_seen_state(), self.old)
        scan.main()
        self.assert_complete()

    def test_interrupted_state_save_recovers_from_archive_without_second_export(self):
        with patch.object(scan, "save_seen_state", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                scan.main()
        self.assertTrue(scan.ARCHIVE_INDEX.is_file())
        self.assertEqual(scan.load_seen_state(), self.old)
        self.items.pop()  # nothing else is waiting
        leftover = scan.pending_analysis("new")
        scan.atomic_text(leftover, "{}")
        with patch.object(scan.daw, "write", side_effect=AssertionError("duplicate export")):
            scan.main()
            scan.main()
        self.assertFalse(leftover.exists())
        self.described.assert_called_once()
        self.assert_complete()

    def test_unreadable_state_is_never_silently_reset(self):
        scan.STATE_FILE.write_text('["old"]')
        self.assertEqual(scan.load_seen_state(), {"seen_ids": ["old"]})
        scan.STATE_FILE.write_text('{"seen_ids":')
        with self.assertRaises(ValueError):
            scan.main()
        self.assertEqual(scan.STATE_FILE.read_text(), '{"seen_ids":')
        self.described.assert_not_called()

    def test_damaged_memory_stops_the_run_and_is_mailed_once(self):
        with patch.multiple(scan, FEEDBACK_STATE_FILE=scan.CACHE_DIR / "feedback.json"):
            for path in (scan.STATE_FILE, scan.FEEDBACK_STATE_FILE, scan.ARCHIVE_INDEX, scan.CACHE_DIR / "voices.json"):
                with self.subTest(path.name):
                    before = path.read_text() if path.exists() else None
                    scan.atomic_text(path, '{"half":')
                    self.mail.reset_mock()
                    for _ in range(2):
                        with self.assertRaisesRegex(ValueError, "is damaged"):
                            scan.main()
                    self.mail.assert_called_once()
                    self.assertIn(path.name, self.mail.call_args.args[1])
                    self.assertEqual(path.read_text(), '{"half":')
                    path.unlink() if before is None else path.write_text(before)
            scan.main()
        self.assertFalse((scan.CACHE_DIR / "stopped.txt").exists())
        self.assert_complete()

    def test_unsent_stop_mail_is_tried_again(self):
        scan.STATE_FILE.write_text("{")
        self.mail.return_value = False
        for _ in range(2):
            with self.assertRaises(ValueError):
                scan.main()
        self.assertEqual(self.mail.call_count, 2)

    def test_stop_in_a_shared_project_goes_to_the_operator(self):
        with patch.multiple(scan, SHARED_FOLDER_ID="x", EMAIL_RECEIVER="team@example.com", EMAIL_SENDER="me@example.com"), \
                patch.object(scan.config, "local", return_value={}):
            scan.mail_stop("disk full")
        self.assertEqual(self.mail.call_args.kwargs["to"], "me@example.com")

    def test_failed_state_replace_preserves_previous_file(self):
        with patch("storage.os.replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                scan.save_seen_state({"seen_ids": ["new"]})
        self.assertEqual(scan.load_seen_state(), self.old)
        self.assertFalse(list(scan.STATE_FILE.parent.glob(".avmapper-*")))

    def test_optional_aaf_without_ffmpeg_does_not_prevent_indexing(self):
        with patch.object(scan, "SHARE_AAF", True), patch.object(scan.daw, "aaf", side_effect=FileNotFoundError("ffmpeg")):
            scan.main()
        self.assert_complete()
