"""One research is one folder: the text of every source under its number, and a log of what was done."""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .databases import key, names

ROOM = 999          # Scuba Cite reads numbers of three digits
NEEDED = {"round": {"searches", "results", "best", "new", "found", "read", "unread", "seconds"}, "source": {"file", "url", "title", "sha256", "read"}}


class Refused(Exception):
    """The command cannot do this. The message says why."""


class Folder:
    def __init__(self, name: str, new: bool = False):
        if not re.fullmatch(r"\w(?:[\w.-]{0,60}\w)?", name):
            raise Refused("the name of a research has letters, digits, '-' and '_', and no blank or slash")
        self.path, self.log = Path(name), Path(name, "log.jsonl")
        others = [p for p in self.path.iterdir() if p.name != ".lock"] if self.path.exists() else []
        if not self.log.exists():           # after the look at the others, because another run may start right now, and it makes the log first
            if not new:
                raise Refused(f"no research with the name {name} here")
            if others:
                raise Refused(f"the folder {name} has other things in it")
            self.path.mkdir(exist_ok=True)

    @contextmanager
    def alone(self) -> Iterator[None]:
        """Runs in one folder wait for each other. The system opens the lock when a run ends or dies."""
        with open(self.path / ".lock", "ab") as lock:
            if os.name == "nt":
                import msvcrt
                for last in [False] * 11 + [True]:      # each try waits ten seconds
                    try:
                        lock.seek(0)
                        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                        break
                    except OSError:
                        if last:
                            raise
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
            self.log.touch()
            (self.path / "sources").mkdir(exist_ok=True)
            yield

    def entries(self, kind: str) -> list[dict]:
        """The rounds or the sources of the log. A line that a stopped run left half written is no entry."""
        out = []
        for line in self.log.read_text(encoding="utf-8", errors="replace").split("\n"):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and NEEDED[kind] <= entry.keys() and type(entry.get(kind)) is int:
                out.append(entry)
        return out

    def sources(self) -> dict[int, dict]:
        """All sources by number. The last entry of a number counts."""
        return dict(sorted({entry["source"]: entry for entry in self.entries("source")}.items()))

    def file(self, source: dict) -> Path:
        return self.path / "sources" / Path(source["file"]).name

    def texts(self, *only: int) -> dict[int, str]:
        files = {n: self.file(source) for n, source in self.sources().items() if n in only or not only}
        return {n: file.read_text(encoding="utf-8", errors="replace") for n, file in files.items() if file.exists()}

    def known(self) -> dict[str, int]:
        """The names of every source with its number. One whose text is gone is not known and can be read again."""
        sources = self.sources()
        originals = {key(source["url"]) for source in sources.values()}
        known = {}
        for n, source in sources.items():
            if self.file(source).exists():
                for name in names(source["title"], source["url"]):
                    known[name] = n
                if (
                    "loaded" in source
                    and (alias := key(source["loaded"])) not in originals
                ):
                    known[alias] = n
        return known

    def write(self, entry: dict) -> dict:
        with open(self.log, "rb+") as log:
            log.seek(max(0, log.seek(0, 2) - 1))
            torn = log.read() not in (b"", b"\n")
            log.write((b"\n" if torn else b"") + json.dumps(entry, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
        return entry

    def keep(self, page: dict, text: str) -> dict:
        """Keep a text under the next number. A page or a text that is there already keeps its number."""
        body, sources, known = f"{page['title']}\n\n{text}\n".encode("utf-8", "replace"), self.sources(), self.known()
        digest = hashlib.sha256(body).hexdigest()
        address = key(page["url"])
        old = next((s for s in sources.values() if key(s["url"]) == address), None)
        if old:
            if self.file(old).exists():
                return {**old, "again": True}
            # Restore the cited number even if the address now redirects to another saved page.
        else:
            there = {
                known.get(address),
                known.get(key(page.get("loaded", page["url"]))),
            } - {None}
            there |= {n for n in known.values() if sources[n]["sha256"] == digest}
            if there:
                return {**sources[min(there)], "again": True}
        files = [int(found[0]) for file in (self.path / "sources").iterdir() if (found := re.match(r"\d+", file.name))]
        n = old["source"] if old else 1 + max([0, *sources, *files])
        if n > ROOM:
            raise Refused(f"a research has at most {ROOM} sources")
        file = self.file(old) if old else self.path / "sources" / f"{n:02}-{slug(page['title'])}.txt"
        entry = self.write({"source": n, "file": f"sources/{file.name}", **page, "characters": len(text), "sha256": digest})
        half = file.with_suffix(".part")
        half.write_bytes(body)
        os.replace(half, file)
        return {**entry, **({"changed": True} if old and old["sha256"] != digest else {})}


def slug(title: str) -> str:
    """A title as a part of a file name that every system takes."""
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return "-".join(re.findall(r"[a-z0-9]+", plain))[:48].strip("-") or "page"
