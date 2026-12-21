import sys
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editorial import coverage  # noqa: E402


def paragraph(prefix, size=60):
    return " ".join(f"{prefix}{chr(97+i//26)}{chr(97+i%26)}" for i in range(size))


class TestEditorialCoverage(unittest.TestCase):
    paragraphs = [paragraph(prefix) for prefix in ("start", "middle", "ending")]

    def test_long_missing_ending(self):
        self.assertEqual(coverage(self.paragraphs, self.paragraphs[:1]),
                         {"last": 1, "supported": 60, "gap": True, "remaining": 120})

    def test_pickup_reaches_end(self):
        self.assertEqual(coverage(self.paragraphs, self.paragraphs[::2]),
                         {"last": 3, "supported": 120, "gap": False, "remaining": 0})

    def test_no_anchor(self):
        for takes in ([], [""], [paragraph("other")]):
            self.assertEqual(coverage(self.paragraphs, takes),
                             {"last": 0, "supported": 0, "gap": False, "remaining": 180})

    def test_parallel_tracks(self):
        self.assertEqual(coverage(self.paragraphs, self.paragraphs[:1]*2),
                         {"last": 1, "supported": 60, "gap": True, "remaining": 120})

    def test_no_splicing_or_counting_overlap_twice(self):
        words = self.paragraphs[0].split()
        for chunks in ((words[:5], words[5:8]), (words[:7], words[:7])):
            self.assertEqual(coverage(self.paragraphs, [" ".join(c) for c in chunks])["last"], 0)
        self.assertTrue(coverage(self.paragraphs, [" ".join(words[:8])])["gap"])

    def test_thresholds(self):
        first = self.paragraphs[:1]
        for a, b, expected in [(49, 50, False), (50, 50, True), (89, 11, False)]:
            self.assertEqual(coverage(first+[paragraph("next", a), paragraph("last", b)], first)["gap"],
                             expected)
