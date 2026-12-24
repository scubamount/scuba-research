import json
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from scuba_research import databases
from scuba_research.databases import ALL, key, merge, names, search
from scuba_research.web import Answer, Unread

ANSWERS = Path(__file__).parent / "answers"
HOSTS = {"en.wikipedia.org": "wikipedia.json", "api.openalex.org": "openalex.json", "api.crossref.org": "crossref.json", "export.arxiv.org": "arxiv.xml",
         "api.github.com": "github.json", "hn.algolia.com": "hackernews.json", "huggingface.co": "huggingface.json"}


def recorded(**broken):
    """Answer like the real databases, with files of this folder. 'broken' has the name of a database and its bytes or its error."""
    def get(url, until, page=True, **more):
        assert page is False, "a database is asked without its robots.txt"
        file = HOSTS[url.split("/")[2]]
        asked.append(url)
        answer = broken.get(file.split(".")[0], None)
        if isinstance(answer, Exception):
            raise answer
        return Answer(url, "application/json", "utf-8", (ANSWERS / file).read_bytes() if answer is None else answer)
    asked = []
    return mock.patch.object(databases, "get", get), asked


class Asking(unittest.TestCase):
    def search(self, *searches, **broken):
        patch, self.asked = recorded(**broken)
        with patch:
            return search(list(searches), 5)

    def test_all_databases(self):
        results, counts, trouble = self.search("Hag Rocks lighthouse")
        self.assertEqual((counts, trouble), ({"wikipedia": 2, "openalex": 2, "arxiv": 1, "github": 2, "hackernews": 2, "huggingface": 1}, {}))         # one of three papers has no title
        by = {r["title"]: r for r in results}
        lamp = by["Lamp oil and the range of the Hag Rocks lighthouse"]
        self.assertEqual((lamp["url"], lamp["year"], lamp["read"], lamp["note"]), ("https://doi.org/10.5555/lamp.1", 2011, "http://archive.example/lamp", "cited 310 times"))
        self.assertTrue(lamp["text"].startswith("The Hag Rocks lighthouse burned colza oil until 1911. We measured the old"), lamp["text"])
        self.assertEqual(by["Hag Rocks lighthouse"]["note"], "The Hag Rocks lighthouse was built in 1883 after the loss of the steamer Marigold & two other ships")
        self.assertEqual(by["Port Ellery (town)"]["url"], "https://en.wikipedia.org/wiki/Port_Ellery_(town)")
        self.assertEqual(by["A model of the light of Hag Rocks lighthouse"]["url"], "https://arxiv.org/abs/9901.00001")
        self.assertEqual(by["Ask: who has seen the Hag Rocks lighthouse?"]["url"], "https://news.ycombinator.com/item?id=102")
        self.assertEqual(results[0]["title"], "Hag Rocks lighthouse")
        self.assertEqual(results, sorted(results, key=lambda r: -r["points"]))

    def test_each_database_gets_few_words_and_every_search(self):
        self.search("Which RFC defines the keeper of the Hag Rocks lighthouse?", "colza oil")
        self.assertEqual(len(self.asked), 10)               # two databases get the whole round in one question
        asked = [unquote(url.replace("+", " ")) for url in self.asked if "openalex" in url or "arxiv" in url]
        self.assertEqual(sorted(url.split("=")[1].split("&")[0] for url in asked), [
            "(RFC AND keeper AND Hag AND Rocks AND lighthouse) OR (colza AND oil)", "(all:RFC AND all:keeper AND all:Hag AND all:Rocks) OR (all:colza AND all:oil)"])
        self.assertTrue(any("srsearch=RFC%20keeper%20Hag%20Rocks%20lighthouse" in url for url in self.asked), self.asked)
        self.assertFalse(any("Which" in url or "@" in url for url in self.asked))

    def test_one_that_fails_does_not_stop_the_others(self):
        for broken in (Unread("status 429 Too Many Requests", 429), Unread("no such host", 404), b"", b"<html>Sorry</html>", b"[]", b'{"items": null}', b'{"items": [{"full_name": 5}]}', b"[" * 100_000):
            results, counts, trouble = self.search("Hag Rocks lighthouse", github=broken)
            self.assertEqual(list(trouble), ["github"], broken)
            self.assertEqual(trouble["github"], str(broken) if isinstance(broken, Unread) else "an answer in an unknown form")
            self.assertEqual(len(counts), 5)
            self.assertTrue(results)

    def test_an_answer_of_another_form(self):
        """A list where a title was, a number where an address was. One bad record makes the whole answer doubtful."""
        for broken in (b'{"items": [{"html_url": 5, "full_name": "hag/rocks", "description": "", "stargazers_count": 1}]}',
                       b'{"items": [{"html_url": "http://reef.example/", "full_name": ["hag"], "description": "", "stargazers_count": 1}]}', b'{"items": 5}', b'[]', b'null', b'"x"', b""):
            results, counts, trouble = self.search("Hag Rocks lighthouse", github=broken)
            self.assertEqual((counts["wikipedia"], trouble), (2, {"github": "an answer in an unknown form"}), broken)
            self.assertNotIn("github", counts)

    def test_crossref_stands_in_for_openalex(self):
        results, counts, trouble = self.search("fog", "Hag Rocks", openalex=Unread("status 429 Too Many Requests", 429))
        self.assertEqual((counts["crossref"], trouble), (2, {"openalex": "status 429 Too Many Requests"}))
        self.assertEqual([url.split("query=")[1].split("&")[0] for url in self.asked if "crossref" in url], ["fog%20Hag%20Rocks"])
        self.assertIn("https://doi.org/10.5555/FOG.2", [r["url"] for r in results])
        for nothing in (b'{"results": []}', b'''{"results": [{"id": "x", "doi": null, "display_name": "Rock and hagfish", "publication_year": 2024, "cited_by_count": 9000,
                        "abstract_inverted_index": null, "best_oa_location": null}]}'''):
            self.assertEqual([self.search("Hag Rocks", openalex=nothing)[1][name] for name in ("openalex", "crossref")], [0, 2], nothing)

    def test_a_name_is_not_another_word_with_the_same_stem(self):
        """OpenAlex and arXiv find "ranging" for Ranger. What a search writes with a capital letter is a name."""
        ship, tool = found("The Ranger lightship", "http://a.example/1", text=""), found("Ranging in fog", "http://a.example/2", text="A ranging device for lightships")
        for searches, kept in (([["Ranger", "lightship"]], [ship]), ([["ranger", "lightship"]], [ship, tool]), ([["Ranger"], ["fog", "device"]], [ship, tool]), ([["Ranger", "Reef"]], [])):
            self.assertEqual(databases.named([ship, tool], searches), kept, searches)
        self.assertEqual(self.search("Hag Lighthouses 1883")[1]["openalex"], 2)

    def test_a_preprint_is_read_as_a_whole(self):
        patch, _ = recorded(openalex=b'''{"results": [{"id": "x", "doi": null, "display_name": "Fog", "publication_year": 2024, "cited_by_count": 1, "abstract_inverted_index": null,
                            "best_oa_location": {"landing_page_url": "http://arxiv.org/abs/9902.00002"}}]}''')
        with patch:
            self.assertEqual(databases.openalex([["fog"]], 1)[0]["read"], "http://arxiv.org/html/9902.00002")
            self.assertEqual(databases.arxiv([["fog"]], 1)[0]["read"], "https://arxiv.org/html/9901.00001")

    def test_a_text_with_missing_words_ends_before_them(self):
        """OpenAlex gives the place of each word, and in a very long text some words are missing. Without the one at place 8 the lamp "is seen from ships"."""
        index = {"The": [0, 5], "lamp": [1, 6], "is": [2, 7], "very": [3], "old.": [4], "seen": [9], "from": [10], "ships.": [11]}
        for places, text in (({"not": [8]}, "The lamp is very old. The lamp is not seen from ships."), ({}, "The lamp is very old."), ({"very": []}, "")):
            patch, _ = recorded(openalex=json.dumps({"results": [{"id": "x", "doi": None, "display_name": "Lamp", "publication_year": 2024, "cited_by_count": 1, "best_oa_location": None,
                                                                  "abstract_inverted_index": {**index, **places}}]}).encode())
            with patch:
                self.assertEqual(databases.openalex([["lamp"]], 1)[0]["text"], text)

    def test_a_free_paper_from_crossref_is_known_by_its_licence(self):
        patch, _ = recorded()
        with patch:
            self.assertEqual({r["url"]: r["read"] for r in databases.crossref([["fog"]], 1)}, {
                "https://doi.org/10.5555/FOG.2": "https://doi.org/10.5555/FOG.2", "https://doi.org/10.5555/empty": ""})

    def test_nothing_at_all(self):
        everything = {file.split(".")[0]: Unread("no such host", 404) for file in HOSTS.values()}
        self.assertEqual(self.search("Hag Rocks", **everything)[:2], ([], {}))

    def test_one_that_is_late(self):
        def second(words, until):               # the first answer comes, the second one is late
            time.sleep(9 if words == ["fog"] else 0)
            return [found("Fog", "http://a.example/")]
        results, counts, trouble = search(["Hag Rocks", "fog"], 0.8, {"slow": lambda words, until: time.sleep(9), "fast": lambda words, until: [], "half": second})
        self.assertEqual((len(results), counts, trouble), (1, {"fast": 0, "half": 1}, {"slow": "no answer in time", "half": "no answer in time"}))
        with mock.patch.object(databases, "INSTEAD", {"down": ("crossref", lambda searches, until: time.sleep(9))}):
            self.assertEqual(search(["Hag Rocks"], 0.8, {"down": lambda words, until: 1 / 0})[1:], ({}, {"down": "an answer in an unknown form", "crossref": "no answer in time"}))

    def test_a_token_only_for_github_and_only_from_its_setting(self):
        keys = {}

        def get(url, until, key="", **more):
            keys[url.split("/")[2]] = key
            raise Unread("enough")
        for setting, sent in (({"GITHUB_TOKEN": "of-the-user", "GH_TOKEN": "another"}, "of-the-user"), ({}, "")):
            with mock.patch.dict("os.environ", setting, clear=True), mock.patch.object(databases, "get", get):
                search(["Hag Rocks"], 5)
            self.assertEqual({host for host, key in keys.items() if key}, {"api.github.com"} if sent else set())
            self.assertEqual(keys["api.github.com"], sent)


def found(title, url, weight=0.0, **more):
    return {"title": title, "url": url, "note": "", "weight": weight, **more}


class Merging(unittest.TestCase):
    def test_one_paper_with_two_addresses_is_one_result(self):
        got = merge([[found("Fog at the Hag Rocks", "https://doi.org/10.5555/fog"), found("Fog lamps", "http://a.example/")],
                     [found("Fog at the Hag Rocks.", "http://archive.example/fog", text="An abstract.")]], [["fog"]])
        self.assertEqual([(r["title"], r["text"]) for r in got], [("Fog at the Hag Rocks", "An abstract."), ("Fog lamps", "")])

    def test_an_article_about_a_paper_is_not_the_paper(self):
        article, paper, copy = (found("On the Songs of the Reef Whale", url) for url in (
            "https://en.wikipedia.org/wiki/On_the_Songs_of_the_Reef_Whale", "https://doi.org/10.5555/whale", "http://archive.example/whale"))
        self.assertEqual([r["url"] for r in merge([[article], [paper], [copy]], [["reef", "whale"]])], [paper["url"], article["url"]])

    def test_what_is_found_twice_or_known_well_stands_higher(self):
        one, two, three = found("Fog one", "http://a.example/1"), found("Fog two", "http://a.example/2"), found("Fog three", "http://a.example/3")
        self.assertEqual(merge([[one, two], [three, two]], [["fog"]])[0]["title"], "Fog two")
        self.assertEqual(merge([[one, {**two, "weight": 0.9}]], [["fog"]])[0]["title"], "Fog two")
        self.assertEqual(merge([[one, found("Fog lamp", "http://a.example/4")]], [["fog", "lamp"]])[0]["title"], "Fog lamp")

    def test_words_in_the_title_count_more(self):
        log = {**found("The log of the keeper", "http://a.example/1"), "note": "fog lamp"}
        self.assertEqual([r["title"] for r in merge([[log, found("Fog lamp", "http://a.example/2")]], [["fog", "lamp"]])], ["Fog lamp", "The log of the keeper"])

    def test_one_list_cannot_count_an_address_twice(self):
        once = merge([[found("Fog", "http://a.example/")]], [["fog"]])[0]["points"]
        self.assertEqual(merge([[found("Fog", "http://a.example/")] * 9], [["fog"]])[0]["points"], once)

    def test_names(self):
        self.assertEqual(key("https://www.Reef.example/a/?utm_source=x&b=1#part"), key("http://reef.example/a?b=1"))
        self.assertNotEqual(key("http://reef.example/c%23"), key("http://reef.example/c%2B%2B"))
        self.assertEqual(key("http://[::1"), "http://[::1")
        self.assertEqual(names("Fog lamps", "http://reef.example/a"), ["reef.example/a"])
        self.assertEqual(len(names("Fog at the old Hag Rocks", "http://reef.example/a")), 2)

    def test_six_databases(self):
        self.assertEqual(list(ALL), ["wikipedia", "openalex", "arxiv", "github", "hackernews", "huggingface"])


if __name__ == "__main__":
    unittest.main()
