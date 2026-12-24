import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("run", ROOT / "bench" / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def result(title, url):
    return {"title": title, "url": url}


class Place(unittest.TestCase):
    TASK = {"title": "The log of Hag Rocks", "known": ["reef.example/log", "bay.example/log/"]}

    def test_the_known_source(self):
        other = result("Fog", "https://fog.example/")
        for right in (result("x", "http://www.reef.example/log/"), result("x", "https://bay.example/log/1883"), result("The Log of Hag Rocks.", "https://copy.example/")):
            self.assertEqual(run.place([other, right], self.TASK), 2, right)
        for wrong in (result("x", "http://reef.example/log/1883"), result("x", "http://reef.example/"), result("The log of Hag Rocks, part 2", "https://copy.example/")):
            self.assertEqual(run.place([other, wrong], self.TASK), 0, wrong)
        self.assertEqual(run.place([result("Fog log", "https://copy.example/")], {**self.TASK, "title": "Fog log"}), 0)          # two words are no proof
        self.assertEqual(run.place([result("The log of Hag Rocks", "https://en.wikipedia.org/wiki/The_log_of_Hag_Rocks")], self.TASK), 0)         # an article about it


class Command(unittest.TestCase):
    def test_an_unknown_word_shows_the_help(self):
        for word in ("--help", "all"):
            done = subprocess.run([sys.executable, ROOT / "bench" / "run.py", word], capture_output=True, text=True, timeout=30)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", run.__doc__ + "\n"))


class Questions(unittest.TestCase):
    def test_the_two_sets(self):
        sets = {name: json.loads((ROOT / "bench" / f"{name}.json").read_text(encoding="utf-8")) for name in ("test", "tune")}
        self.assertEqual({name: len(tasks) for name, tasks in sets.items()}, {"test": 30, "tune": 20})
        self.assertFalse({known for task in sets["test"] for known in task["known"]} & {known for task in sets["tune"] for known in task["known"]})
        for task in sets["test"] + sets["tune"]:
            self.assertEqual((len(task["searches"]), task["question"][-1], bool(task["known"])), (2, "?", True), task)

    def test_the_tables(self):
        """With answers that are made up: only the first question finds its source, in one database, and another database never answers."""
        def collect(name, rounds, columns):
            answers = {" | ".join(searches): {column: [] for column in columns} | {"github": None} for searches in rounds}
            if name == "test":
                answers[" | ".join(rounds[0])]["wikipedia"] = [[self.found("Fog", "http://fog.example/"), self.found("RFC 9110", "https://www.rfc-editor.org/rfc/rfc9110")]]
            else:
                for searches in rounds:
                    answers[" | ".join(searches)]["wikipedia"] = [[self.found(f"{searches[0]} {n}", f"http://reef.example/{n}") for n in range(9)]]
            return answers
        with mock.patch.object(run, "collect", collect), mock.patch.object(run, "day", lambda name: "2026-01-01"):
            table = run.questions("test").split("\n")
            self.assertEqual(table[6:9], ["| all six | 1 of 30 |  |", "| wikipedia | 1 of 30 | 0 |", "| openalex | 0 of 30 | 0 |"])
            self.assertEqual(table[10], "| github | 0 of 30 | 30 |")
            self.assertRegex(table[20], r"semantics of HTTP\? \| [12] \| [12] \| 0 \|")
            self.assertIn("\n| fog | 9/9, 0/9, 0/9, 0/9 | 4 of 4 | 3 | 9 of 9 | 3 | 9 of 9 | 3 | 9 of 9 |\n", run.stops({"fog": [["fog"]] * 4}))
            self.assertIn("\n| fog | 9/9, 0/9 | 2 of 2 | not within 2 | 9 of 9 | not within 2 | 9 of 9 | not within 2 | 9 of 9 |\n", run.stops({"fog": [["fog"]] * 2}))

    @staticmethod
    def found(title, url):
        return {"title": title, "url": url, "note": "", "weight": 0.0}


if __name__ == "__main__":
    unittest.main()
