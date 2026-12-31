# 001b parity: `bloodpipe api` against the Spark History Server

This file records 001b task T089, the acceptance run of `bloodpipe api`
against the History Server goldens of `goldens/shs-4.1.4/` (Spark 4.1.4,
captured by `goldens/capture.py` in FX1's pinned image). The comparison is
`eval/parity/diff.py`'s, through `goldens/check.py`, with T050's strict rules.
Every result is published, including losses, under `docs/utility-gate-2.md`'s
honesty rules. Runs took place on 31 December 2026 on the code PR #1 merged
(`05dde53`).

## Status

`api` answers every History Server request it is specified to answer as the
History Server does, under the strict rules, on both platforms; every input
it does not answer, it refuses with an error that names the cause, and it
answers no input the History Server cannot load.

| Part | Where it ran | Result |
| --- | --- | --- |
| Committed slice-001 goldens (`eval-*`, `fx1-*-plain`, `fx1-*-abrupt-plain`), strict rules (T050) | CI run 52996530074 (`api/test_goldens.py`, macOS arm64 and Linux x86-64); the totals locally on the same commit | **Pass.** 9,196 responses over 16 inputs: 8,937 exact (97.18%); normalised N1 128, N2 31, N3 63, N4 37; 0 differ; 0 `whitespace` notes; none skipped. |
| The same inputs as single-member ZIPs, Stored and Deflate (T051) | CI run 52996530074 (`api/test_zip_input.py`) | **Pass** on both platforms. |
| Synthetic corner cases (T053), 19 inputs, 42,565 golden responses | CI run 52996530074 (`api/test_cases.py`) | **Pass** on both platforms. `tests/run.py` prints only a passing suite's name, so this run's totals and normalisation counts were not recorded. |
| Committed FX1 compressed and rolling captures, 15 inputs | Locally, one `/applications` request each | **Refused, as specified:** see "Refusals". |
| Fetched public corpus (`--local --family fetched`), 56 inputs | Locally (local-only goldens, not committed) | 54 of 56 run: see "Fetched corpus". The 2 EMR inputs move to 001c. |

## Refusals

Every refusal below exits 3 with no stdout byte and names its cause; none is a
mismatch.

| Inputs | `api`'s refusal | Why | Where it is lifted |
| --- | --- | --- | --- |
| 10 FX1 captures compressed with Zstandard, LZ4, LZF or Snappy (`fx1-*-zstd`, `-abrupt-zstd`, `-lz4`, `-lzf`, `-snappy`) | `UNSUPPORTED_CODEC` | 001a's reading layer reads plain logs and ZIPs only. | Slice 002 (rolling and compressed logs). |
| 5 FX1 rolling captures (`fx1-*-zstd-rolling`, `-abrupt-zstd-rolling`, `fx1-4.1.4-plain-rolling`) | `UNSUPPORTED_INPUT` | A rolling log is a directory; `api`'s PATH is one regular file. | Slice 002. |
| 3 fetched multi-attempt sets (`apache-local-1430917381535-attempts`, `apache-broken-last-attempt-incomplete`, `apache-broken-previous-attempt-incomplete`) | `UNSUPPORTED_INPUT` | Two attempt logs of one application, which the History Server merges; `api` takes exactly one PATH (`specs/001b-api/contracts/cli.md`). | 001c: `serve PATH...` loads several PATHs into one catalogue. These are the "status 200 vs exit 3" lines of the fetched run (three example lines per input). |

The committed `synthetic-number-fraction`, `synthetic-total-above-2p63` and
`synthetic-value-above-2p63` cases are refused with `ARITHMETIC_OVERFLOW`,
exit 6, as `docs/shs-compatibility.md` documents (lossy or wrapping arithmetic
is refused, constitution III); `api/test_cases.py` asserts it.

## Fetched corpus

54 of the 56 fetched inputs were run:

- **Loaded by the History Server and compared:** 23 inputs, 7,318
  responses, 7,026 exact (96.01%), 292 equal after documented
  normalisations, 0 differ, 0 `whitespace` notes. The per-normalisation
  counts were not kept: `goldens/check.py` writes them only in its report at
  the end of a complete run, and the run was stopped and resumed in parts to
  free the host for slice 002.
- **Not listed by the History Server:** 28 inputs; `api` refuses every one,
  exit 3. It answers none that the History Server cannot load.
- **Refused by `api`, listed by the History Server:** the 3 multi-attempt sets
  above.
- **Not run, moved to 001c:** `sync-emr-application_1640227485896_0002`
  (21,684 responses) and `sync-emr_missing_sql_events-emr_missing_sql_events`
  (4,088). `api` loads the whole log for every request; measured at 1.1 and
  1.4 s per request, the pair would take about four hours at two jobs. `serve`
  answers every request from one load, so 001c's run takes minutes.

## Notes

- **N6 depends on the capture's launch.** A fresh capture of
  `apache-application_1516285256255_0012` and
  `apache-broken-previous-attempt-incomplete` recorded N6 where the committed
  `index.json` does not. Two more captures of each showed the History
  Server's order of `startTimeEpoch`, `endTimeEpoch` and `lastUpdatedEpoch`
  changing between consecutive launches on identical input (the second input
  had N6 in one capture and not the next). N6 compares the three as a set, so
  no comparison changes; only `index.json`'s count of N6 for a local input
  depends on the launch that captured it. The committed index is kept as it
  is.
- **Runs.** Local runs used `./bloodpipe` built from `05dde53` with full
  output kept under the session's temporary directory.
