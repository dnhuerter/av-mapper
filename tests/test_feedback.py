import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from report_mail import episode_title, feedback_digest, feedback_mail  # noqa: E402


def c(content, quote="", window="[02:02 - 02:16]", resolved=False, sec=122.0):
    return dict(author="Anna Example", content=content, quote=quote, window=window, resolved=resolved, sort_sec=sec)


class FeedbackTest(unittest.TestCase):
    def test_digest_keeps_what_the_receiver_needs(self):
        entries = [
            c("SOUND: echo here", "Some passage"),
            c("SOUND: echo here", "Some passage"),  # same comment in another script copy
            c("SOUND: echo here & credits sound at the end", "Some passage"),  # longer wording wins
            c("SOUND: old idea", "x", resolved=True),
            c("Memo für Anna: rework", "y"),  # memo to herself
            c("Hinweis für Bob: do not record yet", "z"),  # for someone else
            c("Hinweis für Chris: check this", "w"),  # for the receiver
            c("Aussprache: English", "Swiss-Air", window="ca. [00:00 - 01:00]", sec=0),
        ]
        items = feedback_digest(entries, receiver="Chris")
        self.assertEqual([(i["kind"], i["text"]) for i in items],
                         [("sound", "echo here & credits sound at the end"), ("pronunciation", "English"),
                          ("note", "check this")])
        subject, text, html = feedback_mail("2026-12-17_Kopie von Kopie von Show__S01E02 _Test_", items, "de")
        self.assertEqual(subject, "[audiomap] 3 Anmerkungen zu Show S01E02 Test")
        self.assertIn("1 × Sound, 1 × Aussprache, 1 × sonstige Hinweise", text)
        self.assertIn("- 02:02  echo here", text)
        self.assertIn("- Swiss-Air: English\n", text)  # a guessed time is not shown, a short quote leads
        self.assertIn("Swiss-Air", html)

    def test_episode_title(self):
        self.assertEqual(episode_title("2026-12-17_Copy of Show__S01E02"), "Show S01E02")


if __name__ == "__main__":
    unittest.main()


class CrumbsTest(unittest.TestCase):
    def test_path_becomes_folder_trail(self):
        from report_mail import crumbs
        out = crumbs("Folder: /Users/x/Work/1. Edit/2 Edit/2026-12-17_Copy of Show__S01E02")
        self.assertIn("1. Edit", out)
        self.assertIn("<b>Show S01E02</b>", out)
        self.assertNotIn(">Work<", out)  # only the last folders are shown, the full path is in the tooltip
