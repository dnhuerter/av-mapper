"""Cleaning up may only remove what avmapper fetched itself and nobody uses."""
import os
import tempfile
import time
import unittest
from pathlib import Path

import local_copies

OLD = time.time() - (local_copies.KEEP_DAYS + 1) * 86400


class LocalCopiesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder, self.links = self.root / "downloads", self.root / "links"

    def recording(self, key: str, when: float = OLD) -> Path:
        path = self.folder / "by-id" / key / "take.wav"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"sound")
        os.utime(path.parent, (when, when))
        return path

    def test_only_unused_old_copies_go(self):
        unused, indexed, linked, recent = (self.recording(c * 64) for c in "abcd")
        os.utime(recent.parent)
        foreign = self.recording("my own folder")
        (self.links / "S1E1").mkdir(parents=True)
        (self.links / "S1E1" / "Person A.wav").symlink_to(linked)
        script, plan, own = (self.folder / n for n in ("S1E1 script.txt", f"project/{'e' * 64}.pdf", "project/notes.pdf"))
        plan.parent.mkdir()
        for file in (script, plan, own):
            file.write_text("text")
        local_copies.clean(self.folder, {"b" * 64}, self.links)
        self.assertEqual([p.exists() for p in (unused, plan)], [False, False])
        self.assertTrue(all(p.exists() for p in (indexed, linked, recent, foreign, script, own)))

    def test_complete_means_the_size_on_drive(self):
        path = self.recording("a" * 64)
        self.assertTrue(local_copies.complete(path, {"size": "5"}))
        self.assertFalse(local_copies.complete(path, {"size": "6"}))
        self.assertFalse(local_copies.complete(path, {}))  # size unknown: fetch it again
        self.assertFalse(local_copies.complete(path.with_name("gone.wav"), {"size": "5"}))


if __name__ == "__main__":
    unittest.main()
