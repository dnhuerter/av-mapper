import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_new_recordings as cnr  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402


class DriveHiccupTest(unittest.TestCase):
    def test_one_failed_download_skips_that_file_not_the_run(self):
        def download(service, file_id, dest):
            if file_id == "bad":
                raise HttpError(mock.Mock(status=503, reason="Backend Error"), b"")
            return Path(dest)

        items = [{"id": "bad", "name": "a.wav"}, {"id": "ok", "name": "b.wav"}]
        seen: set = set()
        with mock.patch.object(cnr, "download_file", download), \
                mock.patch.object(cnr, "transcribe_with_segments", return_value=[]), \
                mock.patch.object(cnr, "describe", return_value={"_script": None}), \
                mock.patch.object(cnr, "notify_macos") as notify:
            processed = cnr.process_new(None, items, [], seen)
        self.assertEqual([p["file"]["id"] for p in processed], ["ok"])
        self.assertEqual(seen, {"ok"})  # the failed one stays unseen and is retried next run
        self.assertIn("a.wav", notify.call_args[0][1])


if __name__ == "__main__":
    unittest.main()
