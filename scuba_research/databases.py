"""Ask public databases for sources. All of them are official interfaces that work without a key."""
from __future__ import annotations

import html
import json
import math
import os
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Callable
from urllib.parse import quote, unquote, urlencode, urlsplit

from .rank import Index, keywords, terms
from .web import Unread, get, together

ROWS = 20           # results of one search in one database
Found = dict        # url, title, note, weight, and when known: year, text (an abstract), read (a free copy)


def ask(address: str, until: float, key: str = "", **what: Any) -> Any:
    return json.loads(get(f"{address}?{urlencode(what, quote_via=quote)}", until, page=False, accept="application/json", key=key).data)


def weight(count: int | None, top: int) -> float:
    """How well known a result is in its database, from 0 to 1. The step from 10 to 100 counts as much as the one from 100 to 1000."""
    return min(1.0, math.log1p(count or 0) / math.log1p(top))


def strip(text: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())


def named(found: list[Found], searches: list[list[str]]) -> list[Found]:
    """OpenAlex and arXiv compare the stems of words, so Challenger finds "challenging" too, and OpenAlex drops a few names.
    A word with a capital letter in a search is a name. Only results that have all names of one of the searches stay."""
    wanted = [set(terms(" ".join(word for word in words if word[0].isupper()))) for words in searches]
    return [r for r in found if any(one <= set(terms(f"{r['title']} {r['text']}")) for one in wanted)]


def wikipedia(words: list[str], until: float) -> list[Found]:
    data = ask("https://en.wikipedia.org/w/api.php", until, action="query", list="search", format="json", formatversion=2, srlimit=ROWS, srsearch=" ".join(words))
    return [Found(url="https://en.wikipedia.org/wiki/" + quote(r["title"].replace(" ", "_"), safe="/:(),'!*"), title=r["title"], note=strip(r["snippet"]),
                  weight=weight(r["wordcount"], 10_000)) for r in data["query"]["search"]]


def openalex(searches: list[list[str]], until: float) -> list[Found]:
    """Papers and books with all words of one of the searches in title or abstract. The hundred that are cited most come back, and merge() orders them by the words.
    An abstract comes as places of words. In a very long one words are missing, and joined over such a gap "is not affected by" would turn into "is by"."""
    data = ask("https://api.openalex.org/works", until, **{
        "search.title_and_abstract": " OR ".join(f"({' AND '.join(words)})" for words in searches), "sort": "cited_by_count:desc", "per-page": 100,
        "select": "id,doi,display_name,publication_year,cited_by_count,best_oa_location,abstract_inverted_index"})
    out = []
    for r in data["results"]:
        free = (r["best_oa_location"] or {}).get("landing_page_url") or ""
        places = sorted((place, word) for word, at in (r["abstract_inverted_index"] or {}).items() for place in at)
        words = [word for n, (place, word) in enumerate(places) if place == n]              # up to the first one that is missing
        while words and len(words) < len(places) and not words[-1].endswith((".", "!", "?")):          # and then back to the end of a sentence
            words.pop()
        out.append(Found(url=r["doi"] or free or r["id"], title=strip(r["display_name"]), year=r["publication_year"], note=f"cited {r['cited_by_count']} times",
                         weight=weight(r["cited_by_count"], 10_000), text=strip(" ".join(words)),
                         read=free.replace("arxiv.org/abs/", "arxiv.org/html/")))
    return named(out, searches)


def crossref(searches: list[list[str]], until: float) -> list[Found]:
    """Papers and books with many of the words. It often needs ten seconds, so it is asked only when OpenAlex gives no answer or has nothing."""
    data = ask("https://api.crossref.org/works", until, query=" ".join(dict.fromkeys(word for words in searches for word in words)), rows=2 * ROWS,
               select="DOI,title,issued,abstract,is-referenced-by-count,license")
    out = []
    for r in data["message"]["items"]:
        url, cited = f"https://doi.org/{r['DOI']}", r.get("is-referenced-by-count", 0)
        # The page is free with a licence of Creative Commons, unless that is only for the manuscript of the author ("am").
        free = any("creativecommons.org" in one.get("URL", "") and one.get("content-version") != "am" for one in r.get("license") or [])
        out.append(Found(url=url, title=strip((r.get("title") or [""])[0]), year=r["issued"]["date-parts"][0][0], note=f"cited {cited} times",
                         weight=weight(cited, 10_000), text=strip(r.get("abstract")), read=url if free else ""))
    return out


def arxiv(searches: list[list[str]], until: float) -> list[Found]:
    """Preprints with the first four words of one of the searches. Many of them have a page with the whole text."""
    either = " OR ".join(f"({' AND '.join(f'all:{word}' for word in words[:4])})" for words in searches)
    page, a = get(f"https://export.arxiv.org/api/query?{urlencode({'search_query': either, 'max_results': 2 * ROWS})}", until, page=False, gap=3), "{http://www.w3.org/2005/Atom}"
    out = [Found(url=url, title=strip(e.findtext(a + "title")), note="preprint", year=int(e.findtext(a + "published", "0")[:4]), weight=0.0,
                 text=strip(e.findtext(a + "summary")), read=url.replace("/abs/", "/html/"))
           for e in ET.fromstring(page.data).findall(a + "entry") for url in [re.sub(r"v\d+$", "", e.findtext(a + "id", "")).replace("http:", "https:")]]
    return named(out, [words[:4] for words in searches])


def github(words: list[str], until: float) -> list[Found]:
    data = ask("https://api.github.com/search/repositories", until, key=os.environ.get("GITHUB_TOKEN", ""), per_page=ROWS, q=" ".join(words[:4]))
    return [Found(url=r["html_url"], title=r["full_name"], note=strip(r["description"]), weight=weight(r["stargazers_count"], 100_000)) for r in data["items"]]


def hackernews(words: list[str], until: float) -> list[Found]:
    """Stories by title. Numbers and all words after the third are a wish and no condition."""
    data = ask("https://hn.algolia.com/api/v1/search", until, tags="story", hitsPerPage=ROWS, query=" ".join(words),
               optionalWords=" ".join(word for i, word in enumerate(words) if i > 2 or word.isdigit()))
    return [Found(url=r.get("url") or f"https://news.ycombinator.com/item?id={r['objectID']}", title=strip(r["title"]), note=f"{r['points']} points",
                  weight=weight(r["points"], 1000)) for r in data["hits"]]


def huggingface(words: list[str], until: float) -> list[Found]:
    """Models by name."""
    data = ask("https://huggingface.co/api/models", until, limit=ROWS, search=" ".join(words))
    return [Found(url=f"https://huggingface.co/{r['id']}", title=r["id"], note=f"{r['likes']} likes", weight=weight(r["likes"], 5000)) for r in data]


ALL: dict[str, Callable] = {
    "wikipedia": wikipedia, "openalex": openalex, "arxiv": arxiv, "github": github, "hackernews": hackernews, "huggingface": huggingface}
AT_ONCE = ("openalex", "crossref", "arxiv")         # OpenAlex answers 100 questions a day without a key, and arXiv one in three seconds
INSTEAD = {"openalex": ("crossref", crossref)}


def key(url: str) -> str:
    """Two ways to write one address have one key."""
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").removeprefix("www.").removeprefix("dx.")
    except ValueError:
        return url
    query = "&".join(part for part in parts.query.split("&") if part and not part.startswith("utm_"))
    return unquote(f"{host}{parts.path.rstrip('/')}{'?' if query else ''}{query}").lower()


def names(title: str, url: str) -> list[str]:
    """What a result is known by: its address, and a title of more than three words, because a paper has several addresses.
    An article of Wikipedia about a paper has the same title and is not the paper."""
    words = re.findall(r"\w+", title.lower())
    return [key(url), *([" ".join(words)] if len(words) > 3 and ".wikipedia.org/" not in url else [])]


def lots(name: str, asked: list[list[str]]) -> list:
    """What a database is asked in one round: every search alone, or all of them in one question."""
    return [asked] if name in AT_ONCE else asked


def search(searches: list[str], seconds: float = 15, which: dict = ALL) -> tuple[list[Found], dict[str, int], dict[str, str]]:
    """Ask every database for every search. Back come the merged results, how many each database had, and why one gave no answer."""
    until, asked = time.monotonic() + seconds, [keywords(text) for text in searches]
    lists: dict[tuple[int, str], list[Found]] = {}
    counts: dict[str, int] = {}
    trouble: dict[str, str] = {}

    def lane(name: str, question: Callable) -> None:
        trouble[name] = "no answer in time"         # until it has answered everything
        for i, words in enumerate(lots(name, asked)):
            try:
                found = question(words, until)
                if not all(isinstance(one[part], str) for one in found for part in ("url", "title")):
                    raise TypeError
                lists[i, name] = found
            except Exception as error:      # whatever is wrong in an answer, the other databases go on
                trouble[name] = str(error) if isinstance(error, Unread) else "an answer in an unknown form"
                return lane(*INSTEAD[name]) if name in INSTEAD else None
            counts[name] = counts.get(name, 0) + len(lists[i, name])
        del trouble[name]
        if name in INSTEAD and not counts[name]:
            lane(*INSTEAD[name])
    together([lambda name=name, question=question: lane(name, question) for name, question in which.items()], until)
    return merge([lists[at] for at in sorted(lists)], asked), {name: counts[name] for name in (*which, "crossref") if name in counts}, dict(trouble)


def merge(lists: list[list[Found]], searches: list[list[str]]) -> list[Found]:
    """One ranking out of many. A result counts more when it stands high in several lists, has the words of a search, best in its title, and is well known."""
    merged: dict[str, Found] = {}
    same: dict[str, str] = {}
    for found in lists:
        counted = set()
        for place, one in enumerate(found, 1):
            called = names(one["title"], one["url"])
            k = next((same[name] for name in called if name in same), key(one["url"]))
            same.update(dict.fromkeys(called, k))
            old = merged.setdefault(k, {**one, "points": 0.0})
            old["points"] += 0 if k in counted else 1 / (10 + place)
            old["weight"] = max(old["weight"], one["weight"])
            counted.add(k)
            for part in ("text", "read"):
                old[part] = old.get(part) or one.get(part) or ""
    index = Index(f"{r['title']} {r['note']} {r['text']} {r['url']}" for r in merged.values())
    wanted = [terms(" ".join(words)) for words in searches]
    for i, r in enumerate(merged.values()):
        r["fit"], title = (max(index.share(words, where) for words in wanted) for where in (index.bags[i], terms(r["title"])))
        r["points"] *= r["fit"] * (1 + title) * (1 + 2 * r["weight"])
    return sorted(merged.values(), key=lambda r: -r["points"])
