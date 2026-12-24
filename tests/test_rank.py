import unittest

from scuba_research.rank import LONG, Index, best, keywords, passages, stem, terms

SOURCE = """The lamp of Hag Rocks

The lamp was lit in 1883. It burned colza oil until 1911, and then petroleum.

## Range

In clear air the light reached 21 nautical miles. See [the map](http://bay.example/map?lamp=1) for the reefs.

| Year | Ships lost | Fog days |
|---|---|---|
| 1880 | 7 | 60 |
| 1890 | 1 | 63 |

- The keeper lived in the tower
- His wife kept the log
"""


class Words(unittest.TestCase):
    def test_words_for_a_database(self):
        self.assertEqual(keywords("Which paper introduced the lamp of Hag Rocks?"), ["lamp", "Hag", "Rocks"])
        self.assertEqual(keywords("How long did the keeper take?"), ["keeper"])
        self.assertEqual(keywords("paper lamp model"), ["paper", "lamp", "model"])
        self.assertEqual(keywords("CRISPR-Cas9, C++ and node.js; the keeper's lamp. Lamp!"), ["CRISPR-Cas9", "C++", "node.js", "keeper's", "lamp"])
        self.assertEqual(len(keywords("one two three four five six seven eight")), 6)
        self.assertEqual(keywords("the who"), ["the", "who"])
        self.assertEqual(keywords(""), [])

    def test_forms_of_a_word_are_one_word(self):
        for group in ("dive dives dived diving", "battery batteries", "process processes processing", "bridge bridges", "test tests tested testing"):
            self.assertEqual(len(set(map(stem, group.split()))), 1, group)
        for word in ("string", "speed", "red", "glass", "bus", "1960s"):
            self.assertIn(stem(word), (word, "1960"), word)
        self.assertEqual(terms("The Caf\u00e9s, cafe"), ["caf", "caf"])


class Fit(unittest.TestCase):
    def test_a_text_without_the_subject_does_not_fit(self):
        index = Index(["aral sea recovery", "aral sea dam", "aral lake", "coral sea recovery"])
        self.assertEqual(index.share(terms("Aral Sea recovery"), index.bags[0]), 1)
        self.assertLess(index.share(terms("Aral Sea recovery"), index.bags[3]), 0.7)
        self.assertEqual(index.share([], index.bags[0]), 0)
        self.assertEqual(Index([]).bags, [])


class Passages(unittest.TestCase):
    def test_pieces_with_their_line(self):
        got = passages(SOURCE)
        self.assertEqual([(p.line, p.heading) for p in got], [(3, ""), (7, "Range")])
        self.assertIn("See the map for the reefs.", got[1].text)

    def test_a_piece_of_a_table_begins_with_its_first_row(self):
        table = "Title\n\n" + "\n".join(["| Year | Ships |", *(f"| {1700 + i} | {i} |" for i in range(200))])
        self.assertTrue(all(p.text.startswith("| Year | Ships |\n| 1") for p in passages(table)))

    def test_lines_that_are_only_wrapped_are_one(self):
        got = passages("Title\n\nThe ballast   in the tubs acts much as a dense\nfluid. At the rate of one ton for each 3000 feet\nit is enough.\n- one\n- two\n\n   Next   part\n")
        self.assertEqual(got, [(3, "", "The ballast in the tubs acts much as a dense fluid. At the rate of one ton for each 3000 feet it is enough.\n- one\n- two\nNext part")])

    def test_long_paragraphs_are_cut_between_sentences(self):
        got = passages("Title\n\n" + " ".join(["The keeper wrote a letter to his sister in the town."] * 60))
        self.assertGreater(len(got), 5)
        for p in got:
            self.assertLessEqual(len(p.text), LONG + 60)
            self.assertTrue(p.text.endswith("town."))
        self.assertEqual(passages(""), [])

    def test_no_page_can_fill_the_output(self):
        """A line without the end of a sentence, a word without an end, and a row with thousands of cells."""
        for line in ("fog lamp " * 5000, "fog" * 9000, f"| {' | '.join(['fog lamp'] * 3000)} |\n| {' | '.join(['fog'] * 3000)} |"):
            got = passages(f"Title\n\n{line}\n")
            self.assertLessEqual(max(len(p.text) for p in got), 6 * LONG + 1)
            self.assertEqual(sum(p.text.count("fog") for p in got) >= line.count("fog"), True)

    def test_the_best_ones(self):
        texts = {1: SOURCE, 2: "Tern Bank\n\nThe reef has 118 species of fish. The lamp of the diver broke.", 3: SOURCE}
        got = best("How many nautical miles did the light reach in clear air?", texts, 5, 2)
        self.assertEqual((got[0][0], got[0][1].line), (1, 7))
        self.assertEqual(len({p.text for _, p in got}), len(got))          # the same text in two sources is shown once
        self.assertEqual([n for n, _ in best("species of fish", texts, 5, 2)], [2])
        self.assertEqual(best("submarine", texts, 5, 2), [])


if __name__ == "__main__":
    unittest.main()
