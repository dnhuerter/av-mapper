"""Regression tests for recorder counters reused across days, cards and Drive folders."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_new_recordings as c
import detection
import timeline


class RecordingIdentityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        cache = root / "cache"
        self.enterContext(patch.multiple(
            c, CACHE_DIR=cache, DOWNLOAD_DIR=root / "downloads", RECORDINGS_DIR="", SCHNITT_DIR=root,
            EDIT_DIR=root / "edit", RECORDINGS_LINKS_DIR=root / "links", ARCHIVE_INDEX=cache / "archive.json",
            TIMELINE=cache / "timeline.html", DAW="reaper", SHARE_AAF=False, WHISPER_VENV_PYTHON=Path(sys.executable)))
        self.items = [{"id": day, "name": "ZOOM0001.WAV", "folder": day + "/"} for day in ("Monday", "Tuesday")]

    def test_cache_ignores_legacy_stem_and_reuses_only_own_transcript(self):
        legacy = c.CACHE_DIR / "transcripts" / "ZOOM0001.segments.json"
        legacy.parent.mkdir(parents=True)
        legacy.write_text('[{"text":"unattributed"}]')
        paths = [self.root / item["folder"] / item["name"] for item in self.items]
        for path in paths:
            path.parent.mkdir()
            path.write_bytes(b"audio")
        outputs = [Mock(stdout=json.dumps([{"text": p.parent.name}])) for p in paths]
        with patch.object(c.subprocess, "run", side_effect=outputs) as run:
            texts = [c.transcribe_with_segments(p)[0]["text"] for p in paths + paths[::-1]]
        self.assertEqual(texts, ["Monday", "Tuesday", "Tuesday", "Monday"])
        self.assertEqual(run.call_count, 2)
        self.assertEqual(json.loads(legacy.read_text())[0]["text"], "unattributed")

    @staticmethod
    def download(service, file_id, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(file_id)
        return path

    def process(self, when):
        def describe(path, scripts, segments):
            return {"_script": None, "file": path.name, "name_parts": detection.parse_name(path.name),
                    "content": "speech", "source_type": "field_recorder", "duration_s": 30,
                    "recorded_at": when, "time_source": "bwf" if when else None}

        with patch.object(c, "describe", side_effect=describe), patch.object(c, "download_file", self.download), \
             patch.object(c, "transcribe_with_segments", side_effect=lambda p, key: [{"text": p.read_text()}]):
            return c.process_new(None, self.items, [], set())

    def export(self, tracks):
        sessions, _, daw = c.assign_sessions(None, tracks, {}, [], {}, True)
        archive = {}
        c.write_index(tracks, sessions, archive, [], daw)
        return archive

    def test_separate_downloads_and_edits_even_in_same_upload_minute(self):
        for item in self.items:
            item["createdTime"] = "2026-11-04T10:00:00Z"
        tracks = self.process(None)
        archive = self.export(tracks)
        self.assertEqual([p["original"].read_text() for p in tracks], ["Monday", "Tuesday"])
        self.assertEqual(len(archive), 2)
        self.assertEqual(len(timeline.sessions(archive)), 2)
        self.assertNotEqual(tracks[0]["episode_dir"], tracks[1]["episode_dir"])
        for p in tracks:
            self.assertEqual(p["original"].name, "ZOOM0001.WAV")
            entry = archive[str(p["original"])]
            self.assertEqual(entry["transcript"], p["file"]["id"])
            edit, = p["episode_dir"].glob("*.rpp")
            self.assertEqual(edit.read_text().count("      FILE "), 1)
            self.assertIn(str(p["original"]), edit.read_text())

    def test_real_simultaneous_tracks_keep_both_originals_in_one_edit(self):
        tracks = self.process("2026-11-04T10:00:00")
        archive = self.export(tracks)
        self.assertEqual(len(timeline.sessions(archive)), 1)
        folder = tracks[0]["episode_dir"]
        self.assertEqual(len(list(folder.glob("avmapper_report*.json"))), 2)
        edit, = folder.glob("*.rpp")
        self.assertEqual(edit.read_text().count("<TRACK"), 2)
        for p in tracks:
            self.assertEqual(edit.read_text().count(str(p["original"])), 1)
        reports = [p["report"] for p in tracks]
        names = detection.name_tracks(reports, [{"name": "Alex"}, {"name": "Jo"}])
        self.assertEqual(set(names), {r["recording_id"] for r in reports})
        mail = c.session_text(reports, {}, ["", ""], plan={"names": names})
        for r in reports:
            self.assertNotIn(r["recording_id"], mail)
            self.assertIn(r["display_name"], mail)

    def test_mirror_uses_subfolder_and_rejects_ambiguous_path(self):
        c.RECORDINGS_DIR = str(self.root)
        (self.root / "ZOOM0001.WAV").write_text("wrong")
        for item in self.items:
            self.download(None, item["id"], self.root / item["folder"] / item["name"])
        tracks = self.process(None)
        self.assertEqual([p["original"].parent.name for p in tracks], ["Monday", "Tuesday"])
        self.items[1]["folder"] = self.items[0]["folder"]
        c.resolve_mirrors(self.items)
        self.assertTrue(all(item["mirror"] is None for item in self.items))
        tracks = self.process(None)
        self.assertEqual([p["original"].read_text() for p in tracks], ["Monday", "Tuesday"])

    def test_same_name_different_devices_have_distinct_offsets(self):
        tracks = self.process("2026-11-04T10:00:00")
        a, b = [p["report"] for p in tracks]
        b.update(device="Camera", recorded_at="2026-11-04T10:00:03")
        self.export(tracks)
        sync = a["session"]["sync"]
        self.assertEqual(sync[a["recording_id"]]["offset_s"], 0)
        self.assertEqual(sync[b["recording_id"]]["offset_s"], 3)

    def test_local_recordings_on_different_days_keep_their_own_transcripts(self):
        for i, item in enumerate(self.items):
            path = self.root / item["folder"] / item["name"]
            self.download(None, item["id"], path)
            item.update(path=path, id=f"file:{path}", createdTime=f"2026-11-0{i+1}T12:00:00Z")
        outputs = [Mock(stdout=json.dumps([{"text": item["path"].read_text(), "start": 0, "end": 1}])) for item in self.items]
        with patch.object(c.subprocess, "run", side_effect=outputs), \
             patch.object(detection, "analyse", return_value={}), patch.object(detection, "probe", return_value={}), \
             patch.object(detection, "levels", return_value=[]):
            tracks = c.process_new(None, self.items, [], set())
        archive = self.export(tracks)
        self.assertEqual(len(timeline.sessions(archive)), 2)
        for item in self.items:
            entry = archive[str(item["path"])]
            self.assertEqual(entry["transcript"], item["path"].read_text())
            self.assertEqual(entry["recording_id"], c.recording_key(item["id"]))


    def test_revision_and_model_invalidate_segments(self):
        import os
        path = self.root / "take.wav"
        path.write_bytes(b"one")
        key = c.recording_key("fixed")
        old = c.CACHE_DIR / "transcripts/by-id" / f"{key}.segments.json"
        old.parent.mkdir(parents=True)
        old.write_text('[{"text":"stale"}]')
        with patch.object(c.subprocess, "run", return_value=Mock(stdout='[{"text":"new"}]')) as run:
            self.assertEqual(c.transcribe_with_segments(path, key)[0]["text"], "new")
            c.transcribe_with_segments(path, key)
            run.assert_called_once()
            stamp = path.stat().st_mtime_ns
            path.write_bytes(b"two")
            os.utime(path, ns=(stamp, stamp + 1000000000))
            c.transcribe_with_segments(path, key)
            path.write_bytes(b"longer")
            os.utime(path, ns=(stamp, stamp + 1000000000))
            c.transcribe_with_segments(path, key)
            with patch.object(c, "WHISPER_MODEL", "different"):
                c.transcribe_with_segments(path, key)
            self.assertEqual(run.call_count, 4)
