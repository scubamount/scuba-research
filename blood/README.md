# Read saved research with Blood

A source install builds the reader when Blood is on `PATH` on a POSIX system. A platform wheel includes it. With a Python-only wheel or a reader that cannot start, the same command uses Python. Set `SCUBA_RESEARCH_PYTHON=1` to compare with Python.

To use the reader from a checkout, build with Blood 0.0.30. Run the command in the folder that contains your research.

```sh
cd blood
make
cd ../example
PYTHONPATH=.. python3 -m scuba_research status trieste
PYTHONPATH=.. python3 -m scuba_research find trieste 'Challenger Deep 1960' --json
```

`status` reads the log and reports the rounds, verdict and sources. `find` splits the pages into passages and ranks them with BM25. It counts only terms in the query. It still counts the full length of each passage. Neither command writes to the research folder.

`search` and `add` still use Python. To skip Python startup for local commands, run `../scuba_research/_blood` directly from `example`. It only supports `find` and `status`.

## Compare

From `blood/`, use the same Python interpreter as the original command:

```sh
make compare
python3 -B compare.py --generated
python3 -B compare.py --installed "$(command -v scuba-research)"
python3 -B compare.py --time /tmp/research-times.json
```

The comparison checks stdout, stderr, exit code and unchanged files. It includes the example, incomplete logs, repeated sources, missing files, tables, long paragraphs and invalid bytes. The larger input has 40 pages made by shuffling paragraphs from the example. Each timed command runs once to warm up. Then seven pairs run in alternating order. The JSON keeps every pair in nanoseconds, including startup and exit.

`--generated` also checks 256 cases with different source orders, search terms and round budgets. `--installed` measures the installed command, including Python startup, instead of calling the reader directly. Use a native wheel when measuring the speedup.

Calling the reader directly on an Apple M4 Pro with macOS 27.3 and Python 3.15.3, the median for `find --json` on the example went from 69.16 to 4.58 ms. On 40 pages it went from 193.54 to 17.00 ms. The one-minute load average was 8.41. These times do not include a network search or the installed command's Python launcher.

The character tables in `unicode.blood` come from `unicode.py`. Regenerate them when changing the reference Python version. The log reader uses signed 64-bit integers for page and round numbers. Help text uses a fixed width. Other operating systems have not been tested.
