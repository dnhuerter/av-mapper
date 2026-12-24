"""A model process answers many questions, and trouble with one recording never reaches the next."""
import sys
import tempfile
import unittest
from pathlib import Path

import workers

MODEL = '''
import os, subprocess, sys, time
print("a library that talks while it loads")

def answer(what, *args):
    print("progress 50 %")
    if what == "fail":
        subprocess.run([sys.executable, "-c", "import sys; sys.exit('no audio stream')"], check=True, stderr=subprocess.PIPE)
    if what == "crash":
        print("out of memory", file=sys.stderr, flush=True)
        os._exit(1)
    if what == "hang":
        time.sleep(60)
    if what == "child":
        return subprocess.run(["cat"], capture_output=True, text=True).stdout
    return [os.getpid(), *args]
'''


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(workers.stop_all)
        self.script = Path(self.enterContext(tempfile.TemporaryDirectory()), "model.py")
        self.script.write_text(MODEL)

    def ask(self, *args, **options):
        return workers.ask(Path(sys.executable), str(self.script), *args, **options)

    def test_one_process_for_all_recordings(self):
        first = self.ask("ok", "Straße 1.wav")
        self.assertEqual(first[1], "Straße 1.wav")
        self.assertEqual(self.ask("child"), "")  # ffmpeg and the like must not read the questions
        with self.assertRaisesRegex(RuntimeError, "no audio stream"):
            self.ask("fail")
        self.assertEqual(self.ask("ok")[0], first[0])

    def test_crash_and_hang_cost_one_recording(self):
        first = self.ask("ok")[0]
        with self.assertRaisesRegex(OSError, "out of memory"):
            self.ask("crash")
        second = self.ask("ok")[0]
        self.assertNotEqual(first, second)
        with self.assertRaises(TimeoutError):
            self.ask("hang", timeout=0.2)
        self.assertNotEqual(second, self.ask("ok")[0])

    def test_nothing_stays_behind(self):
        self.ask("ok")
        (process, folder), = workers._running.values()
        workers.stop_all()
        self.assertIsNotNone(process.poll())
        self.assertFalse(Path(folder.name).exists())


if __name__ == "__main__":
    unittest.main()
