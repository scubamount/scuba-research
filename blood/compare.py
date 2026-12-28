"""Compare whole commands. Fail on a difference before timing the first pair."""

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COMMANDS = ([sys.executable, "-m", "scuba_research"], [ROOT / "scuba_research/_blood"])
ENV = {
    **os.environ,
    "COLUMNS": "80",
    "PYTHONPATH": str(ROOT),
    "PYTHONDONTWRITEBYTECODE": "1",
    "NO_COLOR": "1",
}


REFERENCE = {**ENV, "SCUBA_RESEARCH_PYTHON": "1"}
CANDIDATE = {k: v for k, v in ENV.items() if k != "SCUBA_RESEARCH_PYTHON"}


def files(root):
    return {
        str(p.relative_to(root)): (
            os.readlink(p)
            if p.is_symlink()
            else p.read_bytes()
            if p.is_file()
            else None
        )
        for p in root.rglob("*")
    }


def pair(root, args, first=0):
    before = files(root)
    times = [0, 0]
    answers: dict[int, tuple[int, bytes, bytes]] = {}
    for index in (first, 1 - first):
        start = perf_counter_ns()
        p = subprocess.run(
            [*COMMANDS[index], *args],
            cwd=root,
            env=REFERENCE if index == 0 else CANDIDATE,
            capture_output=True,
            timeout=20,
        )
        times[index] = perf_counter_ns() - start
        answers[index] = (p.returncode, p.stdout, p.stderr)
        if files(root) != before:
            raise RuntimeError(f"{p.args}: changed the files")
        if (
            p.returncode not in (0, 1, 2)
            or b"Traceback (most recent call last)" in p.stderr
        ):
            raise RuntimeError(f"{p.args}: exit {p.returncode}, {p.stderr[:500]!r}")
    for key, old, new in zip(("status", "stdout", "stderr"), answers[0], answers[1]):
        if old != new:
            if isinstance(old, bytes) and isinstance(new, bytes):
                at = next(
                    (i for i, (a, b) in enumerate(zip(old, new)) if a != b),
                    min(len(old), len(new)),
                )
                old, new = (
                    old[max(at - 40, 0) : at + 80],
                    new[max(at - 40, 0) : at + 80],
                )
            raise RuntimeError(f"{args}: {key} differs. Python {old!r}, Blood {new!r}")
    return times, answers[0]


def compare(root):
    import random

    sys.path.insert(0, str(ROOT))
    from tests.test_rank import SOURCE

    count = 0

    def check(*args):
        nonlocal count
        pair(root, args)
        count += 1

    def both(*args):
        check(*args)
        check(*args, "--json")

    for args in [
        [],
        ["--version"],
        ["find"],
        ["find", "x"],
        ["status"],
        ["status", "--help"],
        ["find", "-h"],
        ["find", "x", "a", "b"],
        ["status", "../x"],
        ["status", "a b"],
        ["find", "missing", "ship"],
        ["status", "--json=x"],
        ["find", "--=x"],
        ["status", "x" * 63],
    ]:
        check(*args)
    example = root / "trieste"
    shutil.copytree(ROOT / "example/trieste", example)
    both("status", "trieste")
    for q in [
        "dive",
        "What year did Trieste dive?",
        "Challenger Deep 1960 bathyscaphe",
        "absentword",
        "",
    ]:
        both("find", "trieste", q)
    check("find", "--js", "trieste", "dive")
    folder = root / "log-test"
    sources = folder / "sources"
    sources.mkdir(parents=True)
    log = folder / "log.jsonl"
    log.touch()
    both("status", folder.name)
    both("find", folder.name, "fog")
    rounds = [
        dict(
            round=i,
            searches=["fog", "lamp"],
            results={"a": 1, "b": 3, "c": 5},
            best=6,
            new=1,
            read=[3, 7],
            unread=[],
            seconds=1.5,
            found=[],
            budget=40,
        )
        for i in range(1, 4)
    ]
    entries = []
    for i, body in [
        (7, SOURCE),
        (3, "Light\r\n\r\nThe café has a lamp.\n" + "Fog and ships. " * 100),
        (
            4,
            "Map\n\n"
            + "| Fog | Ships |\n"
            + "".join(f"| {n} | {n + 2} |\n" for n in range(150)),
        ),
        (1, "Storm\n\nfog " * 12 + "fog" * 1800 + " lamp\n"),
        (5, SOURCE),
    ]:
        file = f"{i}.txt"
        (sources / file).write_bytes(body.encode() + b"\xff\x00\x1b[31m\r\n")
        entries.append(
            dict(
                source=i,
                file=f"elsewhere/{file}",
                title="Fog` <img src=x> ![a](b)\u200b\x1b[0m",
                url="http://reef.example/fog_(1883))\n<img src=x>`![a](b)",
                read="2026-01-01",
                sha256="",
                year=1883,
                part=True,
                why="only [a] <b>",
                copy="2026-01-01",
                again=True,
                changed=True,
            )
        )
    entries += [
        dict(entries[1], title="Changed title"),
        dict(entries[0], source=9, file="missing.txt"),
        dict(entries[0], source=True),
        {"round": 4},
        {"source": 3},
        None,
    ]
    for more in [rounds, [dict(rounds[0], budget=2)], [*rounds] * 4]:
        data = "".join(json.dumps(row) + "\n" for row in entries + more)
        log.write_bytes(data.encode() + b'{"source":')
        both("status", folder.name)
    for q in [
        "fog",
        "ships",
        "cafe",
        "the who",
        "How many nautical miles did the light reach in clear air?",
        "keeper oil",
        "lamp map",
        "1911",
        "lamp",
        "x" * 1600,
        "Hag Rocks",
        "C++ node.js",
    ]:
        both("find", folder.name, q)

    # Keep the measured larger corpus reproducible from the three shipped pages.
    big = root / "big"
    (big / "sources").mkdir(parents=True)
    pages = [
        p.read_text(encoding="utf-8") for p in sorted((example / "sources").iterdir())
    ]
    rng = random.Random(1)
    with (big / "log.jsonl").open("w", encoding="utf-8") as f:
        for i in range(1, 41):
            parts = [p for page in pages for p in page.split("\n\n")[1:]]
            rng.shuffle(parts)
            body = f"Page {i} about the dive\n\n" + "\n\n".join(parts) + "\n"
            name = f"sources/{i:02}-page.txt"
            (big / name).write_text(body, encoding="utf-8")
            print(
                json.dumps(
                    dict(
                        source=i,
                        title=f"Page {i} about the dive",
                        url=f"https://example.org/{i}",
                        file=name,
                        sha256="",
                        read="2026-01-01",
                    )
                ),
                file=f,
            )
    both("status", "big")
    both("find", "big", "Challenger Deep 1960 bathyscaphe")
    print(
        f"{count} commands agree on exit code, stdout and stderr. No changes to files."
    )


def generated(root):
    """Vary the order, search terms, repeated sources and stopping thresholds."""
    import random

    rng = random.Random(21)
    folder = root / "draft"
    pages = folder / "sources"
    pages.mkdir(parents=True)
    terms = "ship ships coral reefs café Québec 海 dive 1911 oil lamp fog".split()
    for case in range(256):
        entries = []
        for i in rng.sample(range(1, 10), rng.randrange(1, 9)):
            page = pages / f"{i}.txt"
            title = f"[{i}] " + rng.choice(terms)
            paragraphs = [
                " ".join(rng.choices(terms, k=rng.randrange(5, 60)))
                for _ in range(rng.randrange(1, 5))
            ]
            page.write_text("\n\n".join([title, *paragraphs]), encoding="utf-8")
            entries.append(
                dict(
                    source=i,
                    title=title,
                    url=f"https://example.org/({i})",
                    file=f"sources/{page.name}",
                    sha256="",
                    read="2026-01-01",
                )
            )
        if case % 3:
            entries.append(dict(entries[0], title="Revised"))
        words = " ".join(rng.choices(terms + ["absent"], k=rng.randrange(1, 5)))
        for i in range(rng.randrange(14)):
            best = rng.randrange(11)
            entries.append(
                dict(
                    round=i + 1,
                    searches=[words],
                    best=best,
                    results={k: 5 for k in terms[: rng.randrange(1, 7)]},
                    new=rng.randrange(best + 1),
                    budget=rng.randrange(1, 12),
                    read=[],
                    unread=[],
                    found=[],
                    seconds=rng.randrange(400) / 10,
                )
            )
        data = "".join(json.dumps(row) + "\n" for row in entries)
        (folder / "log.jsonl").write_text(data, encoding="utf-8")
        args = ["status", folder.name] if case % 2 else ["find", folder.name, words]
        if case % 4 < 2:
            args.append("--json")
        pair(root, args)
    print("256 generated commands agree on exit, stdout, stderr and unchanged files.")


def measure(root, destination):
    def output(*args):
        return subprocess.check_output(args, text=True, timeout=5).strip()

    load = output("uptime")
    runs = []
    record = dict(
        program="scuba-research",
        machine=f"{platform.system()} {platform.release()} {platform.machine()}",
        versions=dict(
            python=platform.python_version(),
            blood=output(os.getenv("BLOOD", "blood"), "-V"),
        ),
        load=load,
        runs=runs,
    )
    if sys.platform == "darwin":
        record["machine"] = (
            output("sysctl", "-n", "machdep.cpu.brand_string")
            + " macOS "
            + platform.mac_ver()[0]
        )
    print(load)
    for work, args in [
        ("status, example", ["status", "trieste"]),
        (
            "find, three pages",
            ["find", "trieste", "Challenger Deep 1960 bathyscaphe", "--json"],
        ),
        ("status, 40 pages", ["status", "big", "--json"]),
        (
            "find, 40 pages",
            ["find", "big", "Challenger Deep 1960 bathyscaphe", "--json"],
        ),
    ]:
        _, expected = pair(root, args)
        rows = []
        for n in range(1, 8):
            times, result = pair(root, args, n % 2)
            if result != expected:
                raise RuntimeError(f"{work}: output differs from warm-up")
            rows.append(times)
            runs.append(
                dict(
                    work=work,
                    pair=n,
                    first=("python", "blood")[n % 2],
                    old_ns=times[0],
                    new_ns=times[1],
                )
            )
        old, new = map(median, zip(*rows))
        print(f"{work}: {old / 1e6:.2f} to {new / 1e6:.2f} ms, {old / new:.2f}x")
    destination.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--time", type=Path, metavar="RESULTS.json")
    parser.add_argument(
        "--installed",
        type=Path,
        help="compare the installed command instead of the standalone executable",
    )
    parser.add_argument(
        "--generated", action="store_true", help="check 256 generated research folders"
    )
    args = parser.parse_args()
    if args.installed:
        COMMANDS[1][0] = args.installed.absolute()
        CANDIDATE.pop("PYTHONPATH")
    with TemporaryDirectory() as tmp:
        compare(Path(tmp))
        if args.generated:
            generated(Path(tmp))
        if args.time:
            measure(Path(tmp), args.time)
