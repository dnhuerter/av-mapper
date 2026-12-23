import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402


class ConfigTest(unittest.TestCase):
    def test_env_beats_file_beats_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "local.json"
            f.write_text(json.dumps({"A": "file", "OLD": "old", "EMPTY": ""}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"AVMAPPER_CONFIG_FILE": str(f), "A": "env"}):
                self.assertEqual(config.get("A"), "env")
                self.assertEqual(config.get("NEW", "OLD"), "old")  # older name as fallback
                self.assertEqual(config.get("EMPTY", default="d"), "d")
                f.write_text("{broken", encoding="utf-8")
                self.assertEqual(config.get("OLD", default="d"), "d")  # Recall and the app go on
                with self.assertRaisesRegex(ValueError, "local.json is damaged"):  # a scan must not run on defaults
                    config.read()


if __name__ == "__main__":
    unittest.main()
