import unittest
from unittest.mock import patch

from benchmarks.check_scripts import cases, local_finding, review
from script_review import assess


def finding(status, evidence="Ende."):
    return {"promise": "Anfang.", "status": status, "evidence": evidence}


class TestScriptReview(unittest.TestCase):
    def test_decisions(self):
        lines = ["Anfang.", "Ende."]
        for s, a, expected in [
            ("open", "open", "ask_story"), ("answered", "open", "ask_take"),
            ("open", "answered", "check_version"), ("unknown", "unknown", "unchecked"),
            ("answered", "answered", "quiet"), ("deferred", "deferred", "quiet"),
            ("inconclusive", "inconclusive", "quiet"), ("deferred", "answered", "unchecked"),
        ]:
            with self.subTest(script=s, audio=a):
                result = assess(lines, lines, finding(s), finding(a))
                self.assertEqual(result["decision"], expected)
                self.assertEqual(bool(result["question"]), expected.startswith("ask_"))

    def test_untrusted_or_unverifiable_evidence(self):
        lines = ["Anfang.", "Mitte.", "Ende."]
        for bad in (None, {}, [1], finding("open", "Mitte."), finding("answered", "Erfunden."),
                    finding("answered", "Ende"), finding("answered", "Anfang."), finding(["open"]),
                    finding("answered", []), dict(finding("answered"), promise="Fake")):
            with self.subTest(bad=bad):
                self.assertEqual(assess(lines, lines, bad, bad)["decision"], "unchecked")

    def test_only_confirmed_sources_in_same_episode_and_version(self):
        scope = ("series", "episode", "version")
        lines = ["Anfang.", "Ende."]
        main = dict(scope=scope, verified=True, file="main", segments=[(0, lines[0]), (5, lines[1])])
        extra = dict(main, file="extra", segments=[(2, "Antwort.")])
        takes = [main, dict(main, file="parallel"), dict(extra, verified=False)]
        for i in range(3):
            wrong = list(scope)
            wrong[i] = "different"
            takes.append(dict(extra, scope=tuple(wrong)))

        def classify(text):
            return finding("open") if text[-1] == "Ende." else finding("answered", "Antwort.")

        result = review(scope, lines + ["Antwort."], takes, classify)
        self.assertEqual(result["decision"], "ask_take")
        self.assertEqual(len(result["audio_sources"][1]), 2)
        result = review(scope, lines + ["Antwort."], takes + [extra], classify)
        self.assertEqual(result["decision"], "quiet")
        self.assertEqual(result["audio_sources"][1], [("extra", 2)])

    def test_missing_data_or_model(self):
        _, (scope, script, takes), _ = next(cases())
        with patch("benchmarks.check_scripts.HTTPConnection") as client:
            client.return_value.request.side_effect = OSError("offline")
            local_finding.cache_clear()
            self.assertEqual(review(scope, [], takes)["decision"], "unchecked")
            client.assert_not_called()
            self.assertEqual(review(scope, script, takes)["decision"], "unchecked")
            client.return_value.close.assert_called_once()
            local_finding.cache_clear()
