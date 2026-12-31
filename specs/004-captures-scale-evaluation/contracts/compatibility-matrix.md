# Contract: the compatibility matrix

`docs/compatibility.md` is written only by `tools/compat/matrix.py` (spec PUB-01 to PUB-03; research R52). Nobody edits it by hand.

## Sources

The script reads these files, plus the git history needed for the lapse rule (the local report's commit must be present; if it is absent, the script exits 2 with a clear error and never lapses rows), and nothing else:

| Source | Gives |
| --- | --- |
| `fixtures/spark/*/*/MANIFEST.json` | Spark version, codec, layout, segment count and digests of each committed capture. |
| `fixtures/corpus.lock.json` | Public inputs: source, commit, path, SHA-256, licence and review status. |
| `goldens/shs-4.1.4/index.json`, `goldens/shs-3.5.10/index.json` | Whether each History Server lists and loads each input. |
| `fixtures/reproduction.json` | Whether each capture reproduces. |
| `tests/report.json` | Pass or fail per test ID, with the commit and platform that ran it, one per CI platform job. |
| `tests/report-local.json` | Committed outcomes (test IDs, pass or fail, commit, platform, no paths) of the suites that need local-only fixtures (fetched corpus, `fixtures/generated/`), from `tests/run.py --local --report` on the macOS reference host, reviewed before commit. |
| `tools/compat/rows.json` | The fixed list of rows: each row's input kind, command, fixture IDs and test IDs. Unsupported kinds are listed here with the refusal code users see. |

## Row result

A row's result is computed, in this order:

1. `refused` when `rows.json` lists the kind as unsupported and its test confirms the refusal code.
2. `untested` when any listed fixture is missing from the lock or manifests, any listed test is absent from the reports or failed, the fixture's capture did not reproduce, or a row rests on `tests/report-local.json` and a product source has changed since that report's commit (the same product-path diff as task T057).
3. `partial` when the tests pass and the kind's expected status is partial (for example a compacted rolling set).
4. `supported` otherwise.

A row also prints the platforms its tests passed on. A row whose tests passed on one platform only says so. A row resting on the local report is marked `local` and names the fetch or capture command that reproduces its fixture.

## Layout

One table per command (`analyse`, `diff`, `api`, `serve`), columns: input kind, fixture (ID and short digest), result, code, tests, platforms. A header states the commit and date of the test reports. The header is the only part of the file that varies with the commit; everything after it depends only on the sources' content. A closing section lists every kind that is out of scope with its basis (spec, Permitted exclusions), and every local-only fixture with the fetch command that reproduces it.

## Drift check

`python3 -I tools/compat/matrix.py --check REPORT...` regenerates the file in memory from the given CI reports and the committed `tests/report-local.json` (merged by test ID, a test counting as passed on each platform whose report passes it) and exits 1 if anything after the header differs from the committed file; the header is not compared. CI runs it offline in one job that downloads the `tests/report.json` artefact of both platform jobs and passes both, so the platforms column is computed from the same two platforms as the committed file.
