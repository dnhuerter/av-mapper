import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import drive_docs  # noqa: E402

GOOGLE_DOC = "application/vnd.google-apps.document"


class DriveDocsTest(unittest.TestCase):
    def setUp(self):
        self.texts = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.service, self.download = mock.Mock(), mock.Mock(side_effect=self.write)
        self.export = self.service.files.return_value.export.return_value.execute
        self.export.return_value = b"Plan"

    @staticmethod
    def write(_service, _file, path):
        path.write_text("Script")
        return path

    def read(self, *files):
        return [(name, text) for name, text, _ in drive_docs.read(
            self.service, [dict(f, folder="Docs/") for f in files], self.texts, str, self.download, 0)]

    def test_only_new_or_changed_documents_are_fetched(self):
        plan = {"id": "1", "name": "Plan", "mimeType": GOOGLE_DOC, "modifiedTime": "a"}
        script = {"id": "2", "name": "S1E1.txt", "modifiedTime": "a"}
        for _ in range(2):
            self.assertEqual(self.read(plan, script), [("Docs/Plan.txt", "Plan"), ("Docs/S1E1.txt", "Script")])
        self.assertEqual((self.export.call_count, self.download.call_count), (1, 1))
        self.export.return_value = b"New plan"
        self.assertEqual(self.read(dict(plan, modifiedTime="b")), [("Docs/Plan.txt", "New plan")])
        self.assertEqual([p.name for p in self.texts.iterdir()], ["1.json"])  # the script is gone from Drive

    def test_pdf_is_not_fetched_when_nothing_can_read_it(self):
        with mock.patch.object(drive_docs.shutil, "which", return_value=None):
            self.assertEqual(self.read({"id": "1", "name": "Contract.pdf"}, {"id": "2", "name": "take.wav"}), [])
        self.download.assert_not_called()

    def test_lost_connection_stops_the_run_but_one_bad_document_does_not(self):
        files = [{"id": str(n), "name": f"{n}.txt", "modifiedTime": "a"} for n in range(5)]
        self.download.side_effect = lambda s, f, p: self.write(s, f, p) if f != "1" else self.fail_once()
        self.assertEqual(len(self.read(*files)), 4)
        self.download.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.read(*[dict(f, modifiedTime="b") for f in files])
        self.assertEqual(self.download.call_count, 5 + drive_docs.LOST)

    @staticmethod
    def fail_once():
        raise TimeoutError


if __name__ == "__main__":
    unittest.main()
