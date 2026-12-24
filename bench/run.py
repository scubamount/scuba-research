"""Two measurements with the real databases. A run keeps the answers in a file and goes on there when it was stopped.
OpenAlex answers 100 questions a day without a key. When it is busy, a run waits and takes longer.

    python3 bench/run.py          How often is a source that is known to be the right one among the first ten results of a round?
                                  30 questions of bench/test.json. About ten minutes, and 30 questions to OpenAlex. Writes bench/RESULT.md.
    python3 bench/run.py tune     The same with the 20 questions on which the tool was set. The result goes to the screen.
    python3 bench/run.py stop     When does the tool say stop, and what is known by then? Five subjects of bench/subjects.json with seven or eight rounds each.
                                  About fifteen minutes, and 39 questions to OpenAlex. Writes bench/STOP.md.
"""
import argparse
import contextlib
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from scuba_research import cli, databases, web  # noqa: E402
from scuba_research.rank import keywords  # noqa: E402

PAUSE = {"github": 6.5}         # GitHub answers ten searches in a minute
ALONE = {**databases.ALL, "crossref": databases.crossref}


def collect(name, rounds, columns):
    """Every round in every database. {"search | other search": {database: a list of results for each question, or null when it gave no answer}}"""
    state, half, lock = HERE / f".{name}-answers.json", HERE / f".{name}-answers.part", threading.Lock()
    answers = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}

    def ask(column, words):
        for wait in (0, *[40] * 9):         # when it is busy, ask again later
            time.sleep(wait)
            try:
                found = ALONE[column](words, time.monotonic() + 30)
                time.sleep(PAUSE.get(column, 0))
                return found
            except web.Unread as error:
                print(f"{column}: {error}", file=sys.stderr, flush=True)
        raise web.Unread("no answer")

    def lane(column):
        silent = 0
        for searches in rounds:
            kept = answers.setdefault(" | ".join(searches), {})
            if column not in kept:
                try:
                    found = [ask(column, words) for words in databases.lots(column, list(map(keywords, searches)))] if silent < 2 else None
                except Exception as error:          # like the tool: whatever is wrong in an answer, it is no answer
                    print(f"{column}: {error!r}", file=sys.stderr, flush=True)
                    found = None
                silent = silent + 1 if found is None else 0
                with lock:
                    kept[column] = found
                    half.write_text(json.dumps(answers), encoding="utf-8")
                    half.replace(state)
    lanes = [threading.Thread(target=lane, args=(column,), daemon=True) for column in columns]
    for one in lanes:
        one.start()
    for one in lanes:
        one.join()
    return answers


def merged(answers, rounds, columns):
    """One ranking out of the answers of these databases in these rounds. Like in the tool, Crossref stands in when OpenAlex has nothing."""
    lists = []
    for searches in rounds:
        kept = answers[" | ".join(searches)]
        instead = ["crossref"] if len(columns) > 1 and "openalex" in columns and not any(kept["openalex"] or []) else []
        lists += [found for column in [*columns, *instead] for found in kept[column] or []]
    return databases.merge(lists, [keywords(search) for searches in rounds for search in searches])


def place(results, task):
    """At which place of the results is the known source? 0: it is not there.
    It counts under each of its addresses, below one that ends with a slash, and with its title when that has more than two words.
    An article of Wikipedia that has the title of a paper is not the paper."""
    def plain(text):
        return re.findall(r"\w+", text.lower())
    for n, r in enumerate(results, 1):
        at = databases.key(r["url"])
        if any(at == databases.key(url) or url.endswith("/") and at.startswith(databases.key(url) + "/") for url in task["known"]):
            return n
        if len(plain(task["title"])) > 2 and plain(task["title"]) == plain(r["title"]) and ".wikipedia.org/" not in r["url"]:
            return n
    return 0


def day(name):
    """When the last answer came."""
    return time.strftime("%Y-%m-%d", time.localtime((HERE / f".{name}-answers.json").stat().st_mtime))


def questions(name):
    tasks = json.loads((HERE / f"{name}.json").read_text(encoding="utf-8"))
    answers = collect(name, [task["searches"] for task in tasks], ALONE)
    columns = {"all six": list(databases.ALL), **{one: [one] for one in ALONE}, "crossref for openalex": [one for one in ALONE if one != "openalex"]}
    places = [[place(merged(answers, [task["searches"]], names), task) for names in columns.values()] for task in tasks]
    lines = [f"# Known sources among the first ten results, {day(name)}", "",
             f"`bench/run.py` asked the {len(tasks)} questions of `bench/{name}.json`. Each one was one round with the two searches that stand there.", "",
             "| Results of | Known source among the first ten | No answer |", "|---|---:|---:|"]
    for n, (column, names) in enumerate(columns.items()):
        silent = sum(answers[" | ".join(task["searches"])][names[0]] is None for task in tasks) if len(names) == 1 else ""
        lines.append(f"| {column} | {sum(0 < row[n] <= 10 for row in places)} of {len(tasks)} | {silent} |")
    lines += ["", "The place of the known source. 0 means that it was not among the results.", "",
              "| Kind | Question | " + " | ".join(columns) + " |", "|---|---|" + "---:|" * len(columns)]
    return "\n".join(lines + [f"| {task['kind']} | {task['question']} | {' | '.join(map(str, row))} |" for task, row in zip(tasks, places)]) + "\n"


def stops(subjects):
    """The real command, with the kept answers and without reading pages, goes through all rounds. What does it say after each one, also with other limits?"""
    answers, limits = collect("stop", [searches for rounds in subjects.values() for searches in rounds], ALONE), (1 / 4, cli.FRESH, 1 / 2)

    def search(searches):
        kept = answers[" | ".join(searches)]
        return merged(answers, [searches], databases.ALL), {one: 1 for one in databases.ALL if kept[one] is not None}, {}

    def replay(rounds, limit):
        """How many of the best results were new in each round, the round after which it says stop, and all names that were known by then."""
        with elsewhere(), mock.patch.object(databases, "search", search), mock.patch.object(cli, "read", lambda *args: ([], [])), mock.patch.object(cli, "FRESH", limit):
            said = [cli.search(argparse.Namespace(name="research", words=words, budget=None)) for words in rounds]
            found = [entry["found"] for entry in cli.Folder("research").entries("round")]
        end = next((n for n, one in enumerate(said, 1) if one["stop"]), 0)
        return ", ".join(f"{one['new']}/{one['best']}" for one in said), end, {name for one in found[:end or None] for r in one for name in databases.names(r["title"], r["url"])}
    lines = [f"# When the tool says stop, {day('stop')}", "",
             "`bench/run.py stop` went through the rounds of `bench/subjects.json`. The first rounds of a subject look at it from different sides. The last three ask the first one again "
             "in other words, so a good rule stops before the end. A limit of 33% means: stop when fewer than 33% of the best results of the last two rounds were new. "
             "The tool has the limit 33%. It was chosen on these five subjects, and there is no separate test.", "",
             "Known: so many of the 40 best results of all rounds together had been found when it stopped, or after the last round.", "",
             "| Subject | New/best that fit, round by round | Rounds that OpenAlex answered | " + " | ".join(f"Limit {limit:.0%}: stops after | Known" for limit in limits) + " |",
             "|---|---|---:|" + "---:|---:|" * len(limits)]
    for subject, rounds in subjects.items():
        best = [databases.names(r["title"], r["url"]) for r in merged(answers, rounds, databases.ALL) if r["fit"] >= cli.FIT][:40]
        ways = [replay(rounds, limit) for limit in limits]
        lines.append(f"| {subject} | {ways[1][0]} | {sum(answers[' | '.join(words)]['openalex'] is not None for words in rounds)} of {len(rounds)} | "
                     + " | ".join(f"{end or f'not within {len(rounds)}'} | {sum(not seen.isdisjoint(names) for names in best)} of {len(best)}" for _, end, seen in ways) + " |")
    return "\n".join(lines) + "\n"


@contextlib.contextmanager
def elsewhere():
    """In an empty folder that goes away."""
    before = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        try:
            yield
        finally:
            os.chdir(before)


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "test"
    if name not in ("test", "tune", "stop"):
        sys.exit(__doc__)
    text = stops(json.loads((HERE / "subjects.json").read_text(encoding="utf-8"))) if name == "stop" else questions(name)
    if name != "tune":
        (HERE / ("STOP.md" if name == "stop" else "RESULT.md")).write_text(text, encoding="utf-8")
    print(text)
