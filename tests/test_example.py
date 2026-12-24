import hashlib
import json
import re
import unittest
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
SOURCES = {entry["source"]: entry for line in (EXAMPLE / "trieste" / "log.jsonl").read_text(encoding="utf-8").splitlines() for entry in [json.loads(line)] if "source" in entry}


class Example(unittest.TestCase):
    def test_each_text_is_the_one_that_was_read(self):
        files = [f"sources/{file.name}" for file in sorted((EXAMPLE / "trieste" / "sources").iterdir())]
        there = {n: entry for n, entry in SOURCES.items() if entry["file"] in files}
        self.assertTrue({4, 6, 7} <= set(there) and len(there) == len(files), files)
        for n, entry in there.items():
            self.assertEqual(hashlib.sha256((EXAMPLE / "trieste" / entry["file"]).read_bytes()).hexdigest(), entry["sha256"], n)

    def test_each_text_and_its_right_are_named(self):
        notice = (EXAMPLE.parent / "NOTICE").read_text(encoding="utf-8")
        for n in (4, 6, 7):
            self.assertIn(SOURCES[n]["url"], notice)

    def test_the_report_cites_what_was_read(self):
        report = (EXAMPLE / "trieste" / "report.md").read_text(encoding="utf-8")
        self.assertEqual({int(n) for n in re.findall(r"\[(\d+)\]", report)}, {4, 5, 6, 7})

    def test_the_error_that_the_readme_names(self):
        line = (EXAMPLE / "trieste" / SOURCES[7]["file"]).read_text(encoding="utf-8").split("\n")[54]
        self.assertTrue(line.startswith("The descent took four hours and 47 minutes"), line)
        self.assertIn("I found no US government text that states the exact time on the bottom or the descent time.", (EXAMPLE / "trieste" / "report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
