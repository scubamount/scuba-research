# Example: the dive of the bathyscaphe Trieste

On 2026-12-24 an agent used the Scuba Research skill to answer this question:

> How did the bathyscaphe Trieste reach the deepest point of the ocean in 1960?

The original run used Claude Code with Claude Sonnet 5.5 in an empty folder. It took 89 seconds and cost $0.21. The agent ran one search round, then added four pages from its own web search. It stopped while the tool still said `Go on`. OpenAlex had rate-limited the search. The agent cited only U.S. government sources.

- [`trieste/report.md`](trieste/report.md) is the corrected report. The original draft missed the descent time and attributed a discrepancy in depth to rounding without evidence.
- [`trieste/log.jsonl`](trieste/log.jsonl) names the round and each of the seven pages that were read, with its SHA-256.
- [`trieste/sources/`](trieste/sources) has the texts of the sources 4, 6 and 7. They are in the public domain, and [NOTICE](../NOTICE) says where they come from.

## The check

**Find the descent time offline.**

From this `example` directory in a POSIX shell, use Python 3.9 or newer:

```sh
PYTHONPATH=.. python3 -m scuba_research status trieste
PYTHONPATH=.. python3 -m scuba_research find trieste "descent hours minutes"
```

`status` lists the seven logged sources. `find` ranks passages in the three files on disk. Neither command fetches pages or runs a model.

In [source 7, line 55](trieste/sources/07-h-041-6-bathyscaphe-trieste-s-deep-dive.txt#L55), Samuel J. Cox of the Naval History and Heritage Command writes, “The descent took four hours and 47 minutes”. The crew planned 30 minutes on the bottom. Sediment blocked further observation after 20 minutes. That tells us when visibility was lost, not exactly when the ascent began.

The depth figures also deserve a closer look. Cox gives 35,797 feet. The [Office of Naval Research](trieste/sources/06-onr-historical-timeline-1960-1970-office-of-nava.txt#L15) gives 35,810 feet. The report keeps both figures rather than guessing why they differ.

## What a reader should know

The original draft said no U.S. government source gave the descent time. That sentence had no citation, so [Scuba Cite](https://github.com/scubamount/scuba-cite) skipped it. The original check with all seven texts marked 16 of 18 cited claims as supported and left four uncited sentences unchecked. Those counts describe the draft, not the corrected report.

Both claims marked `not found` were correct. In one case Cite compared the wrong names. In the other, the draft compared depths across sources. With only the bundled texts, the original check marked 14 claims as supported and returned `no text` twice for source 5.

A word match alone cannot tell you whether a claim is true. Before reporting that information is missing, try different search terms and inspect the passages and the list of available texts.

## Optional online steps

Sources 1, 2 and 3 are uncited Wikipedia articles. Source 5 is a Navy page that quotes a third-party poem. The four texts are not bundled, so a local citation check cannot examine source 5. Source 7 also gives the depth attributed to source 5.

To try to retrieve the missing pages, run this from `example` in a disposable copy. It contacts external sites and can update the folder. Pages may have changed or become unavailable.

```sh
PYTHONPATH=.. python3 -m scuba_research add trieste
```

Without a checkout on the Python path, the equivalent command from `example` is `uvx --from git+https://github.com/scubamount/scuba-research scuba-research add trieste`.

To compare the corrected report with the available texts using Scuba Cite, run the following from `example`. `uvx` may download the tool.

```sh
uvx --from git+https://github.com/scubamount/scuba-cite scuba-cite trieste/report.md trieste/sources
```
