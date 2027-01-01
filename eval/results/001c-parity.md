# 001c: `serve` against the History Server goldens

Slice 001c, task T047 and the parity suites, 1 January 2027. The oracle is the
pinned History Server 4.1.4's answers alone (goldens captured with
`goldens/capture.py`). No body of a fetched log is recorded here: fetched
goldens stay in the gitignored `goldens/.local/`.

## Method

One `serve` per input, started on its staged log (each staged entry one PATH,
so a multi-attempt set is one `serve PATH PATH`), every request of the
golden's `responses.jsonl` sent over HTTP on `127.0.0.1` with the goldens' own
request headers (`Connection: close` among them). An answer matches when its
status, its header names and values in order apart from `Date` (and
`Content-Length` wherever the body is not byte-identical), and its body
(after only the normalisations the golden lists; Jetty's HTML pages byte for
byte apart from the servlet name) equal the golden's. Harness:
`tests/serve/harness.py`; runs: `tests/serve/test_parity.py`,
`tests/serve/test_sets.py`, under `LC_ALL=C TZ=UTC` and
`LC_ALL=hu_HU.UTF-8 TZ=Pacific/Kiritimati`.

## Inputs handed over by 001b (`eval/results/001b-parity.md`)

001b could not run these through `api`: the two EMR inputs take about four
hours because every request reloads the log, and `api` takes one PATH, so it
refuses the multi-attempt sets. Through `serve` each loads once. The corpus
was fetched with `python3 -I fixtures/fetch.py fetch` and the five local
goldens captured with `python3 -I tests/serve/capture_extra.py --goldens ...`
(the goldens' own capture, same image and settings); their response counts
equal `goldens/shs-4.1.4/index.json`'s.

| Input | Responses | Exact | Normalised | Differ | Normalisations the golden lists |
| --- | --- | --- | --- | --- | --- |
| `apache-local-1430917381535-attempts` (two attempt files) | 139 | 126 | 13 | 0 | N1 10, N3 9, N5 3 |
| `apache-broken-last-attempt-incomplete` (two attempt files) | 139 | 124 | 15 | 0 | N1 10, N2 4, N3 9, N5 3, N6 10 |
| `apache-broken-previous-attempt-incomplete` (two attempt files) | 139 | 124 | 15 | 0 | N1 10, N2 4, N3 9, N5 3 |
| `sync-emr-application_1640227485896_0002` | 21,684 | 21,675 | 9 | 0 | N1 8, N3 4, N5 1 |
| `sync-emr_missing_sql_events-emr_missing_sql_events` | 4,088 | 4,077 | 11 | 0 | N1 9, N3 7, N5 2 |
| **Total, per locale** | **26,189** | **26,126** | **63** | **0** | |

Both locales gave the same counts (52,378 responses in all). Exact share
99.76%.

**Defect found and fixed.** The first run found 5 differences, all in
`sync-emr_missing_sql_events`: the History Server answers the SQL list pages
of application attempt `1` with Spark's 404 `no such app: APP/1`, where the
engine answered 200. A job names SQL execution 1, whose
`SQLExecutionStart` is missing from the log, so Spark creates the execution
without a plan graph; `SqlResource`'s `planGraph` lookup then throws
`NoSuchElementException`, which `BaseAppResource.withUI` answers as
`no such app`. The engine now records graphless executions and answers the
list page holding one, and the execution itself, the same way
(`shs/resources/sql.blood`; test
`shs/engine_tests.blood`, "an SQL execution without a plan graph ...").
`api` shares the fix. After it, no response differs.

## Committed goldens

| Suite | Inputs | Responses | Exact | Normalised | Differ |
| --- | --- | --- | --- | --- | --- |
| Slice 001 (`eval-*`, `fx1-*-plain`, `fx1-*-abrupt-plain`), file and single-file ZIP, two locales | 16 | 36,784 | 36,084 | 700 | 0 |
| Slice 002 (every listed `fx1-*` and `set-*`), file, one locale | 43 checks | 112,654 | 112,162 | 492 | 0 |
| The two-attempt pair of task T004 (`tests/serve/shs/attempts/`) | 1 | 3,131 | 3,118 | 13 | 0 |

The wire behaviour (heads, framing, connection outcomes, the head limit,
bad-message answers, idle timing) is compared with the History Server's
captures by `tests/serve/test_wire.py`: 145 of 145 checks, the documented
differences of `docs/shs-compatibility.md` asserted as such.

Also found by the wire captures and fixed in the engine: Jersey matches path
templates on the encoded path, so `/jobs/%30` is not job 0 but falls to the
attempt locator (Spark's 404 with the request URI), as the SP1 capture shows
(`shs/route.blood`).
