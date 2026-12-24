# When the tool says stop, 2026-12-24

`bench/run.py stop` went through the rounds of `bench/subjects.json`. The first rounds of a subject look at it from different sides. The last three ask the first one again in other words, so a good rule stops before the end. A limit of 33% means: stop when fewer than 33% of the best results of the last two rounds were new. The tool has the limit 33%. It was chosen on these five subjects, and there is no separate test.

Known: so many of the 40 best results of all rounds together had been found when it stopped, or after the last round.

| Subject | New/best that fit, round by round | Rounds that OpenAlex answered | Limit 25%: stops after | Known | Limit 33%: stops after | Known | Limit 50%: stops after | Known |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| the dive of the Trieste | 9/9, 1/4, 2/8, 1/5, 0/2, 0/8, 1/9, 0/10 | 8 of 8 | 4 | 31 of 40 | 3 | 30 of 40 | 3 | 30 of 40 |
| lithium-ion battery ageing | 10/10, 7/9, 4/8, 5/9, 5/5, 2/8, 3/10, 1/10 | 8 of 8 | 8 | 38 of 40 | 7 | 37 of 40 | 7 | 37 of 40 |
| the QOI image format | 10/10, 5/5, 7/10, 10/10, 0/10, 0/10, 1/10 | 7 of 7 | 6 | 38 of 40 | 6 | 38 of 40 | 6 | 38 of 40 |
| the recovery of the Aral Sea | 10/10, 5/9, 4/10, 3/9, 3/3, 1/9, 4/10, 2/7 | 8 of 8 | not within 8 | 39 of 40 | 7 | 37 of 40 | 3 | 31 of 40 |
| SQLite write-ahead logging | 10/10, 4/4, 10/10, 6/9, 9/10, 2/10, 0/10, 3/10 | 8 of 8 | 7 | 36 of 40 | 7 | 36 of 40 | 7 | 36 of 40 |
