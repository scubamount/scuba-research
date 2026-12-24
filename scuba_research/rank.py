"""Rank by exact words: the words of a search, how well a text fits them, and the best passages of the sources."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Iterable, Iterator, NamedTuple

STOP = frozenset("""a about all also an and any are as at be been being between but by can could did do does doing done for from had has have having how
i if in into is it its me may might more most must my no nor not of on onto or our over shall should so some such than that the their them then there
these they this those to under us was we were what when where which who whom whose why will with would you your""".split())
# What a question says about the asking and not about its subject.
ASKING = frozenset("""article card code define defined defines describe described describes explain explained find first found happen happened happens
introduce introduced introduces introducing long many mean means model much often paper papers propose proposed proposes publish published repository
report reported reports said say says show showed shows source specified specifies specify studies study take taken takes tell took use used uses using
work works""".split())
QUESTION = re.compile(r"\s*(?:how|what|which|who|whom|whose|when|where|why|is|are|was|were|do|does|did|can|could|should)\b|.*\?\s*$", re.I | re.S)
SENTENCE = re.compile(r"(?<=[.!?])[\"'\u201d\u2019)\]]*\s+(?=[\"'\u201c(\[]?[A-Z0-9])")
PART = re.compile(r"(?:#+|[-*|\u2022]|\d+[.)]) ")          # a list item, a row or a heading begins
LINK = re.compile(r"\[([^\[\]\n]*)\]\(https?://[^\s()]*\)")
LONG = 400          # letters of a passage
CUT = re.compile(rf"\S.{{0,{3 * LONG - 1}}}(?!\S)|\S{{{3 * LONG}}}")          # a sentence or a row that goes on is cut after 1200


def keywords(text: str, most: int = 6) -> list[str]:
    """The words of a search that a database can match. Of a whole question only its subject is left."""
    drop, out = STOP | ASKING if QUESTION.match(text) else STOP, {}
    for word in re.findall(r"[^\W_][\w.+#'\u2019-]*", text):
        word = word.strip(".'\u2019-")
        if word.lower() not in drop:
            out.setdefault(word.lower(), word)
    return (list(out.values()) or text.split())[:most]


def terms(text: str) -> list[str]:
    """The words of a text in a form that can be compared: without case, accents and most endings."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    return [stem(word) for word in re.findall(r"[^\W_]+", plain) if word not in STOP]


def stem(word: str) -> str:
    """dive, dives, dived and diving are one word."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for end in ("ing", "ed", "es", "s", "e"):
        rest = word[:-len(end)]
        if word.endswith(end) and len(rest) > 2 and re.search("[aeiouy]", rest) and rest[-1] + end not in ("eed", "ss"):
            return rest
    return word


class Index:
    """BM25 over texts: a word that few of them have counts more, and a long text has no advantage."""

    def __init__(self, texts: Iterable[str]):
        self.bags = [Counter(terms(text)) for text in texts]
        self.seen = Counter(word for bag in self.bags for word in bag)
        self.length = sum(sum(bag.values()) for bag in self.bags) / (len(self.bags) or 1) or 1

    def rare(self, word: str) -> float:
        return math.log(1 + (len(self.bags) + 0.5) / (self.seen[word] + 0.5))

    def score(self, query: Iterable[str], i: int) -> float:
        bag, wide = self.bags[i], 0.25 + 0.75 * sum(self.bags[i].values()) / self.length
        return sum(self.rare(word) * bag[word] * 2.2 / (bag[word] + 1.2 * wide) for word in dict.fromkeys(query) if word in bag)

    def share(self, query: Iterable[str], words: Iterable[str]) -> float:
        """How much of the query is among these words? From 0 to 1. A word that many of the texts have names the subject and counts more."""
        wanted = dict.fromkeys(query)
        return sum(self.seen[word] for word in wanted if word in words) / (sum(self.seen[word] for word in wanted) or 1)


class Passage(NamedTuple):
    line: int           # in the file of the source
    heading: str        # that it stands under
    text: str


def lines(text: str) -> Iterator[tuple[int, str]]:
    """The lines after the title, each with its number. Lines that only go on in the next one come as one."""
    n, whole, wrapped = 0, "", False
    for i, line in enumerate([*text.split("\n")[1:], ""], 2):
        line = " ".join(line.split())
        if wrapped and line and not PART.match(line):
            whole += f" {line}"
        else:
            if n:
                yield n, LINK.sub(r"\1", whole)
            n, whole = i, line
        wrapped = len(line) > 40 and not line.startswith(("|", "#"))


def passages(text: str) -> list[Passage]:
    """Cut the text of a source into pieces of a few sentences, list items or table rows."""
    out: list[Passage] = []
    piece = heading = top = ""              # top: the first row of a table, which names its columns
    start = 0
    for n, line in [*lines(text), (0, "#")]:
        row, head = line.startswith("|"), line.startswith("#")
        top = top if row else ""
        if piece and (head or not line.strip() and len(piece) > LONG / 2):
            out.append(Passage(start, heading, piece))
            piece = ""
        if head:
            heading = line.strip("# ")
        elif line.strip():
            for i, part in enumerate(part for whole in ([line] if row else SENTENCE.split(line) if len(line) > LONG else [line]) for part in CUT.findall(whole)):
                if piece and len(piece) + len(part) > LONG:
                    out.append(Passage(start, heading, piece))
                    piece = ""
                start = start if piece else n
                piece = f"{piece}{' ' if i else chr(10)}{part}" if piece else f"{top}\n{part}" if row and top else part
            top = top or (line[:3 * LONG] if row else "")
    return out


def best(question: str, texts: dict[int, str], most: int, each: int) -> list[tuple[int, Passage]]:
    """The passages that fit the words of a question best, at most so many of each source."""
    found = [(n, passage) for n, text in texts.items() for passage in passages(text)]
    index, wanted = Index(f"{texts[n].partition(chr(10))[0]} {p.heading} {p.text}" for n, p in found), terms(" ".join(keywords(question, 99)))
    out: list[tuple[int, Passage]] = []
    for score, i in sorted((-index.score(wanted, i), i) for i in range(len(found))):
        n, passage = found[i]
        if score < 0 and len(out) < most and sum(n == m for m, _ in out) < each and all(passage.text != p.text for _, p in out):
            out.append((n, passage))
    return out
