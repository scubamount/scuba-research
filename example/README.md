# Example: the dive of the bathyscaphe Trieste

An agent did this research with the skill on 2026-12-24. It was Claude Code with the model Claude Sonnet 5.5, in an empty folder. It got this question:

> How did the bathyscaphe Trieste reach the deepest point of the ocean in 1960?

It was told to write about 300 words and to cite only texts that the government of the United States wrote, so that the texts can be here. It made one round, read four more pages that it found with its own web search, and was done after 89 seconds. The run cost 0.21 dollars.

- [`trieste/report.md`](trieste/report.md) is the report as the agent left it.
- [`trieste/log.jsonl`](trieste/log.jsonl) names the round and each of the seven pages that were read, with its SHA-256.
- [`trieste/sources/`](trieste/sources) has the texts of the sources 4, 6 and 7. They are in the public domain, and [NOTICE](../NOTICE) says where they come from.

Four texts are not here. 1, 2 and 3 are articles of Wikipedia, which the report does not cite. 5 is a page of the Navy that quotes a poem by somebody else. In this folder, `scuba-research add trieste` reads all four again:

```sh
uvx --from git+https://github.com/scubamount/scuba-research scuba-research add trieste
```

## The check

```sh
uvx --from git+https://github.com/scubamount/scuba-cite scuba-cite trieste/report.md trieste/sources
```

With all seven texts it found 16 of 18 claims. These are the other two and the end of the output:

```text
not found     On 23 January 1960, Lieutenant Don Walsh, USN, and Jacques Piccard descended seven miles to the Challenger Deep, the deepest known point of the Earth's oceans. [4]  (report.md:3)
              claim: USN, source: Trieste
              trieste/sources/04-bathyscaphe-trieste.txt:48: On 23 January 1960, Trieste made history when Lieutenant Don Walsh, USN, and Jacques Piccard descended seven miles to the Challenger Deep—located at the southern end of the Mariana Trench—the deepest known point of the Earth’s oceans.
[...]
not found     The Navy pages differ on the depth: one says 35,797 feet [5]  (report.md:29)
              not in the passage: pages, differ
              trieste/sources/05-h-gram-041.txt:158: On 23 January 1960, Navy Lieutenant Don Walsh and Swiss engineer Jacques Piccard descended in the U.S. Navy bathyscaphe Trieste to the deepest part of the oceans, Challenger Deep in the Mariana Trench near Guam, reaching bottom at 35,797 feet. [...]

18 claims: 16 supported, 2 not found.
4 sentences cite nothing and were not checked.
```

Without the four texts it finds 14, and says `no text` for the two claims with source 5.

## What a reader should know

- The first claim is right. Source 4 says it in nearly the same words, and the check compares the wrong names.
- The second one is a comparison that the agent made. The number is right.
- One sentence of the report is wrong: "I found no US government text that states the exact time on the bottom or the descent time." Line 55 of source 7 says that the descent took four hours and 47 minutes, and it speaks of 20 minutes on the bottom. The sentence cites nothing, so the check did not look at it. The skill tells an agent to ask `find` before it writes such a sentence. This one did not.
- The agent stopped after one round, although the tool said `Go on`. The skill asks for two or three rounds.
