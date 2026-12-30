# Utility evaluation: tasks, inputs and ground truth

This is task U1 in `docs/plan.md`. It implements the accepted change of 29 December 2026 at the top of `docs/brief.md`: with no interviews or pilot users, Bloodpipe's usefulness is tested on public and generated logs. The question is whether an engineer or a coding agent answers on-call questions about a Spark run more correctly, in fewer steps, in less time, and, for an agent, with fewer input tokens, than with `jq`/`grep` over the raw log or with the Spark History Server REST API.

The machine-readable task set is `eval/tasks.json`. The expected answers are in `eval/ground-truth.frozen.json`. The agent protocol is `eval/AGENT.md`.

## Run it

These commands rebuild the evaluation from scratch, in order:

```sh
eval/capture/capture.sh all                  # pinned Spark containers, one at a time
python3 -I eval/capture/derive.py            # the truncated logs
python3 -I fixtures/fetch.py fetch           # FX1's public corpus (opt-in network)
python3 -I eval/capture/fetch_public.py      # fallback, and the expectation files
python3 -I eval/freeze.py                    # fix the expected answers
python3 -I eval/run.py --projection          # every baseline, plus the contract projection
```

`eval/run.py` writes `eval/.out/results.json` and `eval/.out/results.md`. It skips the Bloodpipe arm until a `bloodpipe` binary answers `analyse --json` on the idle vector.

## Ground-truth rule

Every expected answer comes from one of three sources, fixed before any tool runs:

- **Construction.** What the case injected: a driver sleep, skewed keys, a removed shuffle file, a byte prefix.
- **The driver.** The capture's own job groups and `SparkContext.statusTracker`, and the driver's live status store read through its REST API before the session stopped. This store is fed by the listener bus in memory, not by the event log file. It is the same code (`AppStatusListener`) that the History Server uses on replay, so the History Server agreeing on a number is expected and is not evidence of its accuracy; the evaluation compares cost, not the History Server's arithmetic.
- **The source repository's tests.** For public logs, the assertions in their own test suites, cited per case in `eval/cases/public/ground-truth.json`.

No expected answer is derived by parsing an event log. Section 11 rules (the long-tail rule, winners per task index) are applied to the driver's own task records in `eval/lib/facts.py`.

## Tasks

Tasks T01 to T11 are ones Bloodpipe is designed for; T12 to T15 are included to stay honest, because Bloodpipe is expected not to help on them:

| ID | Question | Requirements | Bloodpipe expected to |
| --- | --- | --- | --- |
| T01 | Which completed stage attempt took longest, and does `disk_spill`, `long_task_tail`, `failed_attempts` or none stand out in it? | FR-01, FR-04, AC-05, SC-01. | Help. |
| T02 | Did the run spill: total disk and memory spill bytes, and the stages with disk spill? | FR-05, AC-05, DISK_SPILL. | Help. |
| T03 | Which stage attempts have a long task tail, and what is the index of the slowest task in the worst one? | FR-04, AC-05, LONG_TASK_TAIL. | Help. |
| T04 | The candidate is slower. Was the extra time inside stages or outside all stages? | FR-06, AC-06, section 12 candidate C, V13. | Help. |
| T05 | How many bytes did total shuffle write and read change between two runs? | FR-06, AC-06. | Help. |
| T06 | How many task attempts failed, were killed, and were speculative? | FR-01, AC-05, V03. | Help partly: speculative flags appear only on retained successful slow tasks. |
| T07 | Which stages ran more than one attempt, and how many stage attempts failed? | FR-01, V03. | Help. |
| T08 | Is the log complete, or truncated or in progress? | FR-02, AC-03, SC-04, V05. | Help. |
| T09 | Which detectable differences (input bytes, Spark version) make two runs not the same workload? | FR-07, AC-06, section 7. | Help. |
| T10 | How many jobs succeeded and how many failed? | FR-01, section 2. | Help. |
| T11 | How many input bytes and shuffle read bytes? | FR-01, AC-01. | Help. |
| T12 | Which job group submitted the longest stage attempt? | Section 13 exclusions. | Not help: no job groups, names or SQL text in output. |
| T13 | What was `spark.memory.fraction`? | Section 10. | Not help: environment values are never captured. |
| T14 | On which host did the killed attempt run? | Section 13. | Not help: host names are excluded. |
| T15 | Which data key value caused the skew? | Section 11. | Not help, and nor does any baseline. Agent runs only. |

The T01 standout precedence is fixed as `disk_spill`, then `long_task_tail`, then `failed_attempts`, then `none`. T04 counts the slowdown as inside stages when the summed stage-attempt durations grew by at least half the runtime growth. T12 to T14 are scored like any other task, and an `unanswerable` answer scores as incorrect.

## Generated cases

Every case runs the same workload W in the pinned Spark image from FX1 (`fixtures/capture/`): write 2 million rows to Parquet, read them back, repartition by key with twenty chained SHA-256 hashes per row and aggregate, then sort globally. Local mode is `local[4,2]`, eight shuffle partitions, adaptive execution off, plain uncompressed logs. Each case injects one cause:

| Case | Injected cause | Driver-recorded ground truth |
| --- | --- | --- |
| `4.1.4/base` | None. | 6 jobs succeeded; longest stage 3 attempt 0 (5,305 ms, group `aggregate`); no spill, tail, failures or retries. |
| `4.1.4/base2` | None (a repeat, for run-to-run noise). | As base; shuffle totals identical to base. |
| `4.1.4/skew` | 80 per cent of rows share key 0. | Stage 3 is longest (7,818 ms) and has the only long tail: 8 samples, median 1,460.5 ms, max 6,341 ms, slowest task index 5, which is the partition Spark's Murmur3 hash gives key 0. |
| `4.1.4/spill` | Driver 512 MiB and `spark.memory.fraction` 0.05. | 32,740,348 bytes of disk spill, all in stage 7 (the sort); 69,204,960 bytes of memory spill. |
| `4.1.4/shuffle` | An extra exchange before the keyed repartition. | The aggregate job has three stages instead of two; shuffle write and read both grow by 19,544,841 bytes. |
| `4.1.4/sleep` | An 8-second driver sleep between two jobs. | The extra wall time is outside every stage. |
| `4.1.4/retry` | Partition 3 fails on its first attempt; shuffle files are deleted before a job reuses them. | 9 jobs succeeded; 6 failed task attempts; stages 11 and 12 retried; 1 failed stage attempt. |
| `4.1.4/speculation` | Standalone master with two workers; one straggler sleeps on its first attempt; speculation on. | 1 speculative attempt succeeded on the other host; the original attempt, on `worker-a`, was killed; 0 failed. |
| `4.1.4/input2x` | 4 million rows instead of 2 million. | Input bytes differ from base (126,624 against 132,492; fewer bytes for more rows, because Parquet encodings change); shuffle read doubles. |
| `3.5.10/base-35` | Spark 3.5.10 instead of 4.1.4. | Spark version differs, and so do input bytes (45,573,852: Spark 3.5 reports Parquet input differently). |
| `derived/cut-mid-line` | The first 60 per cent of `base`, cut inside a record, no in-progress marker. | Incomplete by construction. |
| `derived/cut-at-line` | The same prefix, cut after a line feed, so every record parses. | Incomplete by construction. |

Each case has `MANIFEST.json` (image digest, configuration, file digests) and `ground-truth.json`. FX1's `scan.py` passed on every published case: no host names, user names, paths, host addresses or host environment values.

## FX1 and public inputs

These inputs are read in place and never copied into `eval/`:

| Input | Ground truth and source |
| --- | --- |
| `fx1:4.1.4/plain` | 30 jobs succeeded, 1 failed: FX1 `expected/job-status.json`, from the driver. |
| `fx1:4.1.4/zstd-rolling` | 118 succeeded, 1 failed; complete (clean stop, no in-progress marker): FX1 `MANIFEST.json`. |
| `fx1:4.1.4/abrupt-plain` | Incomplete: the driver was killed with SIGKILL, per FX1 `MANIFEST.json`. |
| `public:apache-local-1422981780767` | Jobs 0 and 2 succeeded, job 1 failed; stage 2 attempt 0 failed; longest stage 0 attempt 0 (591 ms): Spark's `HistoryServerExpectations`. Spark 1.x format. |
| `public:apache-application_1628109047826_1317105` | One killed speculative attempt (task 4), no failures: `stage_with_speculation_summary_expectation.json`. |
| `public:sparkdoctor-real` | 4 jobs succeeded, 0 failed: SparkDoctor's `SparkEventLogParserTest`. |
| `public:sparkdoctor-skewed` | Long tail in stage 4 (10 tasks, min 1,000 ms, max 9,000 ms, mean 1,800 ms): the same test. |
| `public:sparkdoctor-memory-spill` | 419,430,400 bytes of memory spill in stage 14: the same test. |

Public logs are fetched by FX1's `fixtures/fetch.py` or by `eval/capture/fetch_public.py` into gitignored directories, and their SHA-256 must match `eval/cases/public/sources.json`. The two SparkDoctor fixtures marked skewed and memory spill are hand-written synthetic logs with no stage completion records, which tests how each tool handles skeletal input.

## Known limits

These limits apply to every result:

- The scripted recipes are expert lower bounds written by someone who knows the schema and the answer's shape. Real agents explore more. `eval/AGENT.md` measures that.
- Output tokens are estimated as bytes divided by four. Agent runs use the provider's billed counts.
- One workload family dominates the generated cases. The public inputs and the 3.5.10 capture are the second, independent workload for SC-06.
- The History Server is timed through `docker exec`, which adds tens of milliseconds per call; the harness also records curl's own request time.
