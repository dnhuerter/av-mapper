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

    def test_changed_original_refreshes_analysis_without_repeating_edit_or_mail(self):
        item = self.items[0]
        item["local_version"] = scan.sources.file_version(self.audio.stat())
        scan.main()
        edit = next(scan.EDIT_DIR.rglob("*.rpp"))
        edit.write_text("manual edit")
        self.audio.write_bytes(b"replacement")
        item["local_version"] = scan.sources.file_version(self.audio.stat())
        scan.transcribe_with_segments.return_value = [{"text": "replacement"}]
        scan.main()
        scan.main()
        entry = json.loads(scan.ARCHIVE_INDEX.read_text())[str(self.audio)]
        self.assertEqual(entry["transcript"], "replacement")
        self.assertEqual(entry["source_version"], item["local_version"])
        self.assertEqual(self.described.call_count, 2)
        scan.report.assert_called_once()
        self.assertEqual(list(scan.EDIT_DIR.rglob("*.rpp")), [edit])
        self.assertEqual(edit.read_text(), "manual edit")

    def test_drive_revision_is_not_confused_with_another_upload(self):
        item = self.items[0]
        item.update(size="9", modifiedTime="day1", md5Checksum="one")
        scan.main()
        scan.main()
        self.described.assert_called_once()
        item.update(md5Checksum="two")
        scan.main()
        self.assertEqual(self.described.call_count, 2)
        self.assert_complete()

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

    def test_timeline_failure_still_indexes_and_reports_once(self):
        with patch.object(scan.timeline, "html", side_effect=RuntimeError("stop")):
            scan.main()
        self.assertFalse(scan.TIMELINE.exists())
        self.assertIn(str(self.audio), json.loads(scan.ARCHIVE_INDEX.read_text()))
        self.assertIn("new", scan.load_seen_state()["seen_ids"])
        self.assertFalse(scan.report.call_args.kwargs["timeline_ready"])
        scan.main()
        scan.report.assert_called_once()
        self.described.assert_called_once()
        self.assertEqual(len(list(scan.EDIT_DIR.rglob("*.rpp"))), 1)

    def test_interrupted_state_save_recovers_from_archive_without_second_export(self):
        with patch.object(scan, "save_seen_state", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                scan.main()
        self.assertTrue(scan.ARCHIVE_INDEX.is_file())
        self.assertEqual(scan.load_seen_state(), self.old)
        with patch.object(scan.daw, "write", side_effect=AssertionError("duplicate export")):
            scan.main()
            scan.main()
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
