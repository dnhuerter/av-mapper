import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import search  # noqa: E402
import sources  # noqa: E402
from report_mail import drives_text  # noqa: E402

AUDIO = {".wav", ".m4a"}


class ScanTest(unittest.TestCase):
    def test_sync_folder_items_skip_unsettled(self):
        with tempfile.TemporaryDirectory() as d:
            old, fresh = Path(d, "a", "take1.WAV"), Path(d, "take2.wav")
            old.parent.mkdir()
            for f in (old, fresh, Path(d, "notes.txt"), Path(d, "._take1.wav")):
                f.write_bytes(b"x")
            os.utime(old, (time.time() - 600,) * 2)
            os.utime(Path(d, "._take1.wav"), (time.time() - 600,) * 2)
            items, drives = sources.scan([d, str(Path(d, "unplugged"))], AUDIO)
        self.assertEqual([i["name"] for i in items], ["take1.WAV"])  # fresh file still syncing, txt and ._ ignored
        self.assertEqual(items[0]["id"], f"file:{old}")
        self.assertEqual(drives, {})

    def test_copy_inside_a_logic_project_counts_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "Cut.logicx/Media/Audio Files"
            media.mkdir(parents=True)
            for path, text in ((Path(tmp) / "Host.wav", "same"), (media / "Host.wav", "same"),
                               (media / "Pickup.wav", "only here"), (Path(tmp) / "Guest.wav", "long"), (media / "Guest.wav", "other")):
                path.write_text(text)
            later = datetime.now(timezone.utc) + timedelta(days=1)
            found = sorted(str(i["path"].relative_to(tmp)) for i in sources.scan([tmp], {".wav"}, later)[0])
        self.assertEqual(found, ["Cut.logicx/Media/Audio Files/Guest.wav", "Cut.logicx/Media/Audio Files/Pickup.wav",
                                 "Guest.wav", "Host.wav"])

    def test_bit_identical_copy_is_transcribed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = [{"id": n, "path": Path(tmp) / n} for n in ("a.wav", "copy.wav", "other.wav", "tried.wav")]
            for item, text in zip(items, ("same", "same", "else", "same"), strict=True):
                item["path"].write_text(text)
            heard = []

            def transcribe(path, key):
                saved = Path(tmp) / f"{key}.segments.json"
                if not saved.exists():
                    heard.append(path.name)
                    saved.write_text(path.name)
            sources.transcribe_first(items, {"tried.wav"}, Path(tmp), str, transcribe)
            self.assertEqual(heard, ["a.wav", "other.wav"])
            self.assertEqual((Path(tmp) / "copy.wav.segments.json").read_text(), "a.wav")

    def test_drive_id_survives_rename(self):
        self.assertEqual(sources.mount_of(Path("/Volumes/Drive A/Interviews/x.wav")), Path("/Volumes/Drive A"))
        self.assertIsNone(sources.mount_of(Path("/Users/someone/Dropbox/x.wav")))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sources, "VOLUMES", Path(d)), \
                mock.patch.object(sources, "volume_uuid", return_value="UUID-1"):
            for name in ("Drive A", "Drive B"):  # same disk, renamed
                f = Path(d, name, "Interviews", "ZOOM0001.WAV")
                f.parent.mkdir(parents=True)
                f.write_bytes(b"x")
                os.utime(f, (time.time() - 600,) * 2)
                items, drives = sources.scan([d], AUDIO)
                self.assertEqual(items[0]["id"], "vol:UUID-1:Interviews/ZOOM0001.WAV")
                self.assertEqual(drives["UUID-1"]["name"], name)
                Path(d, name, "Interviews", "ZOOM0001.WAV").unlink()


class MemoryTest(unittest.TestCase):
    def test_heads_up_once_after_a_day(self):
        now = datetime(2026, 12, 17, 9, tzinfo=timezone.utc)
        drive = {"id": "UUID-1", "name": "Drive A", "mount": "/Volumes/Drive A"}
        archive = {"/Volumes/Drive A/x.wav": {"drive_id": "UUID-1", "drive": "Drive A"}}
        memory = {}
        self.assertEqual(sources.update_memory(memory, {"UUID-1": drive}, archive, now), [])
        self.assertEqual(sources.update_memory(memory, {}, archive, now + timedelta(hours=3)), [])  # short break: quiet
        away = sources.update_memory(memory, {}, archive, now + timedelta(days=2))
        self.assertEqual([(d["name"], d["recordings"]) for d in away], [("Drive A", 1)])
        self.assertEqual(sources.update_memory(memory, {}, archive, now + timedelta(days=3)), [])  # once per absence
        self.assertIn("Drive A", drives_text(away, lang="en")[1])
        self.assertIn("Drive A", drives_text(away, lang="de")[1])
        sources.update_memory(memory, {"UUID-1": drive}, archive, now + timedelta(days=4))  # back: may alert again
        self.assertFalse(memory["UUID-1"]["alerted"])

    def test_search_says_drive_is_unplugged(self):
        archive = {"/Volumes/Drive A/memo.m4a": {"display_name": "Person A, voice memo", "drive": "Drive A"}}
        self.assertIn('external drive „Drive A“, not connected', search.answer_text("memo", search.search(archive, "memo")))


if __name__ == "__main__":
    unittest.main()
