import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scuba_research.folder import Folder, Refused, slug

ROOT = Path(__file__).resolve().parent.parent
RUN = """import os, sys
from scuba_research.folder import Folder
folder = Folder("fog", new=True)
def keep(n, text):
    return folder.keep({"title": f"Page {n}", "url": f"http://reef.example/{n}", "read": "2026-01-02", "words": "fog"}, text)
"""


class FolderCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)

    def start(self, code, *args):
        return subprocess.Popen([sys.executable, "-c", RUN + code, *map(str, args)], env={**os.environ, "PYTHONPATH": str(ROOT)}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def keep(self, folder, title, url, text, **more):
        with folder.alone():
            return folder.keep({"title": title, "url": url, "read": "2026-01-02", "words": "fog", **more}, text)


class Names(FolderCase):
    def test_only_a_folder_right_here(self):
        for name in ("..", ".", "../x", "a/b", "a\\b", "/tmp", "a b", "", "-x", ".x", "a\n", "a\0", "~", "C:", "x" * 70):
            with self.assertRaises(Refused, msg=repr(name)):
                Folder(name, new=True)
        self.assertEqual(os.listdir(), [])
        for name in ("fog", "fog-1.2_b", "\u0444\u043e\u0433", "7"):
            Folder(name, new=True)

    def test_a_folder_with_other_things_is_left_alone(self):
        Path("photos").mkdir()
        Path("photos", "fog.jpg").touch()
        for name in ("photos", "nothing"):
            with self.assertRaises(Refused):
                Folder(name, new=name == "photos")
        self.assertEqual(os.listdir("photos"), ["fog.jpg"])

    def test_file_names(self):
        self.assertEqual(slug("../../etc/passwd: \u00c9tude <of> \"fog\"\n| 1960?"), "etc-passwd-etude-of-fog-1960")
        self.assertEqual(slug("\u6df1\u6d77"), "page")
        self.assertLessEqual(len(slug("fog " * 100)), 48)


class Keeping(FolderCase):
    def test_a_page_keeps_its_number(self):
        folder = Folder("fog", new=True)
        self.assertEqual(self.keep(folder, "Fog", "http://reef.example/fog", "One")["source"], 1)
        self.assertEqual(self.keep(folder, "Fog", "http://bay.example/fog", "Two", loaded="http://bay.example/fog/2026")["source"], 2)       # the same title is another page
        for url, text, number in (("https://www.reef.example/fog/", "Other text", 1), ("http://bay.example/fog/2026", "Three", 2), ("http://copy.example/", "One", 1)):
            again = self.keep(folder, "Fog", url, text)
            self.assertEqual((again["source"], again["again"]), (number, True), url)
        self.assertEqual(sorted(os.listdir("fog/sources")), ["01-fog.txt", "02-fog.txt"])
        self.assertEqual(Path("fog/sources/01-fog.txt").read_bytes(), b"Fog\n\nOne\n")
        self.assertTrue(all(re.match(r"0*(\d{1,3})(?![^\W_])", name) for name in os.listdir("fog/sources")))      # the form that Scuba Cite reads

    def test_a_text_that_was_taken_away_comes_back_under_its_number(self):
        folder = Folder("fog", new=True)
        for n in (1, 2):
            self.keep(folder, f"Page {n}", f"http://reef.example/{n}", f"Text {n}")
        os.remove("fog/sources/01-page-1.txt")
        self.assertEqual(list(folder.texts()), [2])
        self.assertNotIn("changed", self.keep(folder, "Page 1", "http://reef.example/1", "Text 1"))
        os.remove("fog/sources/01-page-1.txt")
        self.assertEqual({k: v for k, v in self.keep(folder, "Page 1, new", "http://reef.example/1", "New").items() if k in ("source", "file", "changed")},
                         {"source": 1, "file": "sources/01-page-1.txt", "changed": True})
        self.assertEqual(folder.texts(), {1: "Page 1, new\n\nNew\n", 2: "Page 2\n\nText 2\n"})

    def test_a_file_of_the_user_keeps_its_number_too(self):
        folder = Folder("fog", new=True)
        self.keep(folder, "Fog", "http://reef.example/fog", "One")
        Path("fog/sources/7-mine.txt").write_text("Mine\n")
        self.assertEqual(self.keep(folder, "Lamp", "http://reef.example/lamp", "Two")["source"], 8)

    def test_letters_that_no_file_can_hold(self):
        folder = Folder("fog", new=True)
        self.keep(folder, "Fog \ud800", "http://reef.example/\ud800", "One \udfff")
        self.assertEqual(folder.texts(), {1: "Fog ?\n\nOne ?\n"})

    def test_a_log_cannot_lead_out_of_the_folder(self):
        Path("secret.txt").write_text("secret")
        folder = Folder("fog", new=True)
        self.keep(folder, "Fog", "http://reef.example/fog", "One")
        entry = {**folder.sources()[1], "file": "../../secret.txt"}
        folder.write(entry)
        self.assertEqual(folder.texts(), {})
        self.keep(folder, "Fog", "http://reef.example/fog", "Two")
        self.assertEqual(Path("secret.txt").read_text(), "secret")


class Accidents(FolderCase):
    def test_many_runs_at_the_same_time(self):
        runs = [self.start("""for n in range(int(sys.argv[1]), 40, 2):
    with folder.alone():
        keep(n, f"Text {n}")
""", i) for i in (0, 1, 0, 1)]           # two pairs that keep the same pages
        self.assertEqual([run.communicate(timeout=60)[1] for run in runs], [""] * 4)
        folder = Folder("fog")
        self.assertEqual(list(folder.sources()), list(range(1, 41)))
        self.assertEqual(len(folder.log.read_text().splitlines()), 40)
        self.assertEqual({source["url"].split("/")[-1] for source in folder.sources().values()}, {str(n) for n in range(40)})
        for n, body in folder.texts().items():
            self.assertEqual(body, f"Page {folder.sources()[n]['title'].split()[1]}\n\nText {folder.sources()[n]['title'].split()[1]}\n")

    def test_two_runs_that_start_together(self):
        """One run makes the folder while the other one looks at it: the log comes first, and the other one looks for it last."""
        made, touch, mkdir, iterdir = [], Path.touch, Path.mkdir, Path.iterdir
        with mock.patch.object(Path, "touch", lambda path: made.append(path.name) or touch(path)), \
                mock.patch.object(Path, "mkdir", lambda path, **more: made.append(path.name) or mkdir(path, **more)):
            with Folder("fog", new=True).alone():
                pass
        self.assertEqual(made, ["fog", "log.jsonl", "sources"])

        def begin(path):                # the other run goes on right after this one has looked
            there = list(iterdir(path))
            Path("bell/log.jsonl").touch()
            Path("bell/sources").mkdir()
            return iter(there)
        os.mkdir("bell")
        with mock.patch.object(Path, "iterdir", begin):
            Folder("bell", new=True)

    def test_a_run_that_dies_while_it_writes(self):
        run = self.start("""os.replace = lambda *args: os._exit(9)
with folder.alone():
    keep(1, "Text 1")
""")
        run.communicate(timeout=60)
        self.assertEqual(run.returncode, 9)
        folder = Folder("fog")
        self.assertEqual((folder.texts(), folder.known()), ({}, {}))
        self.assertEqual(self.keep(folder, "Page 1", "http://reef.example/1", "Text 1")["source"], 1)
        self.assertEqual(self.keep(folder, "Page 2", "http://reef.example/2", "Text 2")["source"], 2)
        self.assertEqual(sorted(os.listdir("fog/sources")), ["01-page-1.txt", "02-page-2.txt"])

    def test_a_damaged_log(self):
        folder = Folder("fog", new=True)
        self.keep(folder, "Page 1", "http://reef.example/1", "Text 1")
        with open("fog/log.jsonl", "ab") as log:
            log.write(b'[]\n5\n{"source": "2"}\n{"source": 2}\n{"round": 1}\n\xff\xfe\n{"source": 3, "file": "sour')       # and the last line is half written
        self.assertEqual((list(folder.sources()), folder.entries("round")), ([1], []))
        self.assertEqual(self.keep(folder, "Page 2", "http://reef.example/2", "Text 2")["source"], 2)
        self.assertEqual(list(folder.texts()), [1, 2])
        self.assertEqual(json.loads(folder.log.read_text(encoding="utf-8", errors="replace").splitlines()[-1])["source"], 2)

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs a folder that cannot be written")
    def test_a_read_only_folder(self):
        os.chmod(".", 0o500)
        self.addCleanup(os.chmod, os.getcwd(), 0o700)
        run = subprocess.run([sys.executable, "-m", "scuba_research", "add", "fog", "http://127.0.0.1/"], env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertRegex(run.stderr, r"^scuba-research: .*Permission denied.*\n$")


if __name__ == "__main__":
    unittest.main()
