# Slice 002 parity record

Tasks T076, T080 and T082 of `specs/002-rolling-and-compressed/tasks.md`. This file holds the proposed text for `docs/shs-compatibility.md` (T076), and later the finish-gate runs (T080) and the acceptance totals (T082).

## Proposed text for `docs/shs-compatibility.md` (T076)

This section is handed to the owner of `docs/shs-compatibility.md`, who decides the final wording. It rewrites the two paragraphs that describe the prototype (plan inconsistency 11) and adds the documented differences of plan inconsistencies 3, 5, 6 and 7 and spec SHS-09. Each History Server outcome below is the pinned History Server 4.1.4's own, recorded in the goldens captured on 31 December 2026 (`goldens/shs-4.1.4/index.json`).

### Codecs (replaces the prototype paragraph)

Bloodpipe reads single files and rolling segments that are plain or compressed with Zstandard, LZ4, Snappy or LZF, the codecs Spark writes, as the History Server does. Each of LZ4, Snappy and LZF shipped only after it decoded Spark's own captures to the digests Spark's reader recorded, passed its synthetic vectors, and passed 9,000 damaged-stream cases with no unsafe acceptance (`docs/decisions/0010-codecs.md`). Bloodpipe recognises a codec from the content as well as the name; the History Server uses only the name's last suffix. `analyse` also reads gzip, which the History Server cannot.

### Compacted rolling logs (replaces the prototype paragraph)

Reading starts at the last `.compact` file and continues through the later segments, as Spark's reader does; files before the compacted index are never opened. FX2 (`fixtures/spark/4.1.4/zstd-rolling-compacted/`) is written by the pinned History Server's own compactor, and its golden is captured. `analyse` marks such a report partial with `COMPACTED_SOURCE`, because the compactor has already dropped the events of finished jobs.

### Documented differences

| Input | History Server 4.1.4 | Bloodpipe | Basis |
| --- | --- | --- | --- |
| A rolling set in a directory without the `eventlog_v2_` prefix (for example `before/`). | Lists no application (`set-plain-renamed-dir`, `set-zstd-renamed-dir`). | `analyse` and `diff` recognise the set by its contents. `api` and `serve` answer as the History Server answers the same files under their written names (SHS-09). | Plan inconsistency 3; spec SHS-09. |
| A compressed file with no codec suffix, or with `.zst`. | No suffix: listing fails with `MalformedInputException` (the bytes are read as text). `.zst`: `CODEC_NOT_AVAILABLE` (`set-zstd-no-suffix`, `set-zstd-zst`). | `analyse` and `diff` decode it by content. `api` and `serve` answer as the History Server answers the file under its written name (SHS-09). | Spec SHS-09. |
| A damaged compressed stream. | Depends on where the decoder's exception lands during replay; not reproducible. | `api` refuses with `CORRUPT_STREAM`; `analyse` reports `CORRUPT_STREAM_DATA` (partial) after usable events, or `CORRUPT_STREAM` before any. | Plan inconsistency 5. |
| A Zstandard frame whose window is above 64 MiB (levels 20 to 22 with long windows). | zstd-jni decodes up to its own 128 MiB default. | Refused with `RESOURCE_LIMIT`, exit 6 (brief section 13's memory bound). | Plan inconsistency 6. |
| A gzip file. | `CODEC_NOT_AVAILABLE` (`set-plain-gzip`). | `analyse` and `diff` read it; `api` and `serve` refuse with `HISTORY_SERVER_CANNOT_LOAD` and the cause (escalation E1's default). | Plan inconsistency 7. |
| A Databricks rollover set. | Lists no application (`set-dbc-rollover`). | `analyse` and `diff` read it in rollover-number order; `api` and `serve` refuse it (SHS-05; E1's default). | Plan inconsistency 7. |
| A rolling set with two status files. | Picks one by its listing order. | Refused with `UNSUPPORTED_LAYOUT`. | Plan inconsistency 7. |

Two further History Server outcomes from the same captures matter for `api` in phase 5. A rolling set with a middle gap, an index repeated among the read files, a leading gap, or no status file is not listed by the History Server, while `analyse` reports it partial (`MISSING_SEGMENT`) or refused (`DUPLICATE_SEGMENT`, `UNSUPPORTED_LAYOUT`). For the leading gap, Spark's reader accepts the set, but its listing finds no application start, because segment 1 held it.

## Finish gate (T080)

[CI run 53027302218](https://github.com/haemodynamics/bloodpipe/actions/runs/53027302218), on `0de3306` (pull request #3, merged as `a055f90`), 31 December 2026:

| Job | Steps | Result |
| --- | --- | --- |
| `Blood (ubuntu-24.04)` | `blood check`, `blood lint` and `blood test` over every CI package, `blood build`, `python3 -I oracle/check.py` (526 runs across 215 vectors and 26 diff pairs, 0 failing), `python3 -I tests/run.py` (38 suites, 0 failing). | Passed. |
| `Blood (macos-15)` | The same. Its first attempt was assigned no runner and was cancelled; the re-run of that job alone passed (about 106 of its 120 minutes). | Passed. |

The scheduled job's vendor, fuzz and memory suites: [dispatched run 53126142344](https://github.com/haemodynamics/bloodpipe/actions/runs/53126142344), on `bb18ac5` (pull request #7, merged as `2649283`), 1 January 2027. This run carries every gate step above as well, on both platforms, with the CI jobs now sharded: `oracle/check.py` gave 526 runs across 215 vectors and 26 diff pairs, 0 failing, in each of the five Blood jobs; `tests/run.py` gave 0 failing suites in every shard. It also ran the separate scheduled `api` suites job (38 suites, 0 failing). The scheduled suites ran in `Blood (macos-15 3/3)` and `Blood (ubuntu-24.04 2/2)`, with these results:

| Suite | macOS arm64 | Linux x86-64 |
| --- | --- | --- |
| `tests/inputs/test_vendor.py`, corpus fetched | 99 of 99. | 99 of 99. |
| Codec fuzz, seeds 1 to 3, 3,000 cases per codec per seed | 0 unsafe acceptances. | 0 unsafe acceptances. |
| `tests/limits/test_codec_limits.py` (SO-12, SO-13) | 14 of 14. | 14 of 14. |
| 3 GiB Zstandard stream against the same cut short | 197.4 MB against 194.0 MB. | 186.3 MB against 186.3 MB. |
| 1,000 segments against 100 | 192.2 MB against 191.9 MB. | 185.6 MB against 185.8 MB. |
| gzip above 100 to 1 against the same cut short | 186.3 MB against 186.2 MB. | 178.8 MB against 179.0 MB. |
| 64 MiB window against its bound (level-1 peak, plus 2 × window + 128 KiB, plus 16 MiB) | 240.9 MB against 345.3 MB. | 224.7 MB against 337.4 MB. |

Earlier dispatched runs failed these suites: 53054678980 (fuzz timeout, and growth with input length from the task store's merge) and 53116288064 (macOS only, allocator-held blocks). Pull request #7 fixed both, recorded in the amendment to `docs/decisions/0004-task-store.md`.

## Acceptance (T082)

Every part below has passed, CI's included: T080's scheduled suites passed in dispatched run 53126142344, so T082 is complete.

### FX1, FX2 and set goldens ([CI run 53027302218](https://github.com/haemodynamics/bloodpipe/actions/runs/53027302218))

`tests/api/test_goldens.py` and `tests/api/zipwrap.py` over every `fx1-*` and `set-*` golden, in CI's `goldens-002` job, six shards each, no input skipped:

| Inputs | Responses | Exact | Normalised | Differing |
| --- | --- | --- | --- | --- |
| Plain (every FX1 capture, FX2 and every set case) | 56,327 | 56,018 (99.45%) | 309 | 0 |
| The same, wrapped as History Server-style ZIPs with stored members | 56,327 | 56,018 (99.45%) | 309 | 0 |
| The same, with Deflate members | 56,327 | 56,018 (99.45%) | 309 | 0 |

Normalisations, each one the golden lists for that response: N1 128, N1 with N6 40, N2 57, N3 84.

Refusals by cause, for the 14 set inputs the History Server does not list: `HISTORY_SERVER_CANNOT_LOAD` for 10 (its rolling segments are not numbered consecutively: the middle gaps and repeated indexes, 4; not exactly one status file, 2; no application start, the leading gaps, 2; no gzip codec, 1; Databricks rollover parts, 1), and 4 answered as the History Server answers their written names, an empty listing (SHS-09: the renamed directories, 2; Zstandard without a suffix and as `.zst`, 2).

`tests/inputs/test_equivalence.py` and `tests/golden/test_v09.py` ran in `tests/run.py` on both platforms in the same run (0 failing). Codec gates: LZ4, Snappy and LZF passed (`docs/decisions/0010-codecs.md`).

### Sync Computing inputs, `goldens/check.py --local` (31 December 2026)

The History Server goldens of the fetched Sync Computing inputs were captured on this machine (`goldens/capture.py 'sync-*'`, one container at a time; they stay in the gitignored `goldens/.local/`, so this part runs locally, not in CI), then checked with `goldens/check.py --local --cmd 'bloodpipe api {log} {endpoint}'`:

| Inputs | History Server | `api` |
| --- | --- | --- |
| `sync-databricks-eventlog-2`, `sync-databricks.json` | Loaded. | 4,578 responses: 4,550 exact, 28 normalised, 0 differing. |
| 12 inputs: the Databricks rollover parts, the messy variant's parts (`.zip.gz` included), `sync-databricks.json.gz`, the `missing-dbc-event` and `missing-first-part` parts, `mixed_parsed-similarity.gz` and `non-unique-context-id` | Not listed. | Every one refused (exit 3), never answered. |
| `sync-emr-application_1640227485896_0002`, `sync-emr_missing_sql_events-emr_missing_sql_events` | Loaded (21,684 and 4,088 responses). | Not compared here: at 1.1 to 1.4 s per `api` request they take about four hours, and 001b moved their full comparison to 001c's History Server comparison, where `serve` answers from one load (`docs/plan.md`, coordination notes). |

`tests/inputs/test_vendor.py` with the corpus fetched and the approved order manifest: 99 of 99 checks.
