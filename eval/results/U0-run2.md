# U0 prototype utility gate: second run

This file records the second run of task U0, made after the first run failed (`eval/results/U0.md`, which stands unchanged). It applies the revised report contract in the accepted changes at the top of `docs/brief.md` and the "Accepted correction" in `docs/utility-gate.md` (commit `df47684`). Runs took place on 30 December 2026. Every result is published, including the tasks the prototype loses.

## Outcome

The revised prototype **fails criterion 1 again**, on one task (T03), so under the gate slice 001 stops before `/speckit.implement`. It also fails criteria 3 and 4, and passes criterion 2:

| Criterion | Run 1 | Run 2 |
| --- | --- | --- |
| 1. Never less correct (T01 to T11 in run 2, per the correction) | Fail: 6 tasks below the best baseline. | **Fail:** T03 only, 2/3 against 3/3. |
| 2. Fewer fabrications | Pass. | **Pass:** 0 for every tool once T15 is void, and 0 on candidate C. |
| 3. Clearly cheaper on the core tasks | Fail: 2,990 median tokens and 3 calls against 624 and 1.5. | **Fail:** 1,511 median tokens and 3 calls against 624 and 1.5. The limits were 312 tokens or 0.75 calls. |
| 4. Wins overall (60% of 14 tasks) | Fail: 2 of 15. | **Fail:** 0 of 14. The prototype ties on accuracy everywhere except T03, T12 and T14, and costs more tokens than the History Server on every task. |

Accuracy improved substantially: the prototype got 34 of 42 agent runs right on T01 to T14, against 28 of 42 in run 1. jq got 40 and the History Server 39. Of the prototype's 8 misses, 6 are T12 and T14, which no conformant report can answer. In the scripted runs the prototype went from 31 to 36 of 41 scripted instances; jq scored 39 and the History Server 38. There are 41 instances, not the 42 that `eval/results/U0.md` states, because T15 is agent-only; that file's per-task scripted tables are correct. The remaining loss is cost: every run-2 agent first read the help text, which is about 80% of the bytes it saw.

## What changed

### Prototype

`proto/bloodpipe_proto.py` was revised from the brief's accepted changes only; `oracle/` was not read. The changes:

- **`tasks.speculative`:** added at application and stage scope.
- **`tasks.unmeasured`:** follows the owner decision on task ends without `Task Metrics`. Totals cover measured attempts only.
- **`LEGACY_ATTEMPT_ID`:** when no record carries `Stage Attempt ID`, attempt 0 is assumed and the warning is informational. Otherwise records missing the field are still quarantined.
- **`settings`:** the eleven allowlisted properties from `SparkListenerEnvironmentUpdate`, null when unset or not a plain number, size or boolean. `diff` reports `SETTINGS_CHANGED`, which sets comparability to changed.
- **`analyse --summary` and `diff --summary`:** the diff summary gives `stage_covered_ms`, the union of stage attempt intervals with overlaps counted once, and `outside_stages_ms`, which is runtime minus covered time. It also gives only the non-zero metric changes and the comparability reasons.
- **`--fields F[,F]`:** emits only the named top-level result fields, in the normal envelope. An unknown field exits 2.
- **`analyse --help` and `diff --help`:** list every JSON field with its unit, including the summary fields.

After the trim described under summary sizes, the prototype was frozen before any run-2 agent run. In particular, the help text was not shortened after the core runs showed its cost, because that would have tuned the prototype to observed results partway through the run.

### Sanity checks (section 12, rerun)

These came out as follows:

| Input | Result |
| --- | --- |
| B | 12000 ms wall time, stage 7.0 at 9000 ms, executor time 15000 ms, 800 shuffle bytes, 4096 disk spill bytes, median 1000, max 8000, ratio 8.00. Only `DISK_SPILL` and `LONG_TASK_TAIL` are raised. |
| B against C | Runtime +3000 ms (+25.00%); every stage and metric delta 0. `diff --summary` gives a stage-covered change of 0 and an outside-stages change of +3000. |
| R | 9 terminal attempts (1 killed, 1 speculative), 8 duration samples, 900 shuffle bytes, median 1000. |
| D | As R, plus one `DUPLICATE_EVENT` warning; still complete. |
| M | 7 shuffle samples, a null shuffle total, and a null shuffle delta against B. |
| Section 6 idle example | Identical apart from `tool_version` and the two additions the revision requires: `tasks.speculative` and `tasks.unmeasured`, and `settings`. |

### Recipes and harness

`eval/baselines/proto/T01.sh` to `T14.sh` now use the shortest correct form:

- **`--summary`:** T01, T04, T05 and T09.
- **`--fields`:** T02, T03, T06, T07, T08, T10, T11 and T13.
- **Unanswerable by design:** T12 and T14 still answer `unanswerable`.

The `eval/run.py` hook from run 1 is unchanged.

### Agent runs

Only the prototype arm was rerun: 45 fresh `general` subagents, three per task with the same instances. The prompt template and allowed commands were byte-identical to run 1, and no agent was told anything new beyond what `--help` prints. The `jq` and `shs` agent runs are the first run's, reused unchanged as the correction requires. The measurement, grading, normalisation and fabrication rules are run 1's (see `eval/results/U0.md`). The scorer is `proto/agent/score2.py`.

Compliance: no agent read a log directly, every run used only the shell, and the maximum was 5 tool calls. All 45 runs read `--help` first. 8 runs used `--summary` and 12 used `--fields`.

**Wall time is not comparable between runs.** The run-2 prototype sessions ran 12 at a time under heavier load, and their median wall times of 130 to 330 s reflect queueing at the model provider, not the tool. No criterion uses wall time.

## Summary sizes

The prototype was measured on every eval input, with the rolling Zstandard log decompressed first. The figures are JSON envelope bytes:

| Output | Minimum | Median | Maximum |
| --- | --- | --- | --- |
| `analyse --summary --json` (20 inputs) | 631 | 1,006 | 1,140 |
| `diff --summary --json` (6 task pairs) | 830 | 917 | 1,026 |
| Full `analyse --json`, for comparison | 2,250 | 6,349 | 7,147 |
| Full `diff --json`, for comparison | 13,573 | 13,630 | 13,790 |

A first version came out at up to 1.39 KB. Before any agent run, it was trimmed to meet "at most about 1 KB": no duplicate `status` in `result`, `outcome` only when not succeeded, and metric changes as `[absolute, percent]`.

The help text is 262 bytes at the root, 5,845 bytes for `analyse --help` and 3,030 bytes for `diff --help`.

## What still loses, and why

These points come from the transcripts and the numbers below:

- **T03 (criterion 1):**
  - **What failed:** the SparkDoctor `skewed` fixture has no `Task End Reason` on any task end. Under section 11, an end without a recognised reason is "other" plus `UNKNOWN_TASK_END_REASON`, so the stage has no successful duration samples and no tail can be computed. The prototype agent said `unanswerable`. The jq agent in run 1 assumed the tasks succeeded and matched the expectation, stage 4.
  - **The decision this needs:** whether a missing (not unknown) end reason should default to success on a documented legacy path, like `LEGACY_ATTEMPT_ID`, or whether this hand-written fixture should be void. The fixture also has no stage completion. This is a contract question for the owner. It cannot be decided from the run.
- **T07 run 1:** the agent read stage 11's lone attempt 1 as "not retried", the same reading two baseline agents made in run 1. The prototype ties the baselines at 2/3.
- **T12 and T14:** these stay unanswerable by design (job groups and hosts are excluded). They count against criterion 4 only.
- **Cost (criteria 3 and 4):**
  - **The help text dominates.** Every agent read `--help` and then `analyse --help` or `diff --help` before querying. On the core tasks that is a median of 5,082 bytes of help against 1,443 bytes of answer data.
  - **Excluding help, criterion 3 still fails narrowly.** The core median would be 361 tokens against the History Server's 624 (the limit is 312), and 1 call against 1.5 (the limit is 0.75). This is a sensitivity check, not the verdict: the gate counts everything the agent read.
  - **The History Server is cheaper on every task.** Its REST endpoints return the few fields an agent asks for, often in one call. A 1 KB summary does not beat a targeted 200-byte query on logs this small.
  - **Improvement over run 1:** token cost roughly halved on the core tasks (2,990 down to 1,511), and every T04 run attributed the slowdown correctly, from the stage-covered figure.

## Results

### Criteria (corrected gate)

Criterion 1 covers T01, T02, T03, T04, T05, T06, T07, T08, T09, T10, T11. Criteria 2 and 4 cover T01, T02, T03, T04, T05, T06, T07, T08, T09, T10, T11, T12, T13, T14. T15 is void.

| Criterion | Measure | Result |
| --- | --- | --- |
| 1. Never less correct | Tasks where proto accuracy is below the best baseline: T03 (2/3 against 3/3) | **fail** |
| 2. Fewer fabrications | Fabricated attributions: jq 0, shs 0, proto 0; proto on candidate C (T04-sleep) 0 | **pass** |
| 3. Clearly cheaper on core tasks | Median est. tokens: jq 1217.5, shs 623.5, proto 1511.0 (run 1: 2990.0; needs at most 311.75). Median calls: jq 2.0, shs 1.5, proto 3.0 (run 1: 3.0; needs at most 0.75) | **fail** |
| 4. Wins overall | Tasks where proto beats every baseline: 0 of 14 (none); needs 8.4 | **fail** |

Outcome: **fails criterion 1 or 2: stop slice 001 before implement and revise the report contract**.

### Per-task comparison for criterion 4

| Task | proto correct | best baseline correct | proto median est. tokens | jq | shs | proto beats every baseline |
| --- | --- | --- | --- | --- | --- | --- |
| T01 | 3/3 | 3/3 | 2002 | 1038 | 725 | no |
| T02 | 3/3 | 3/3 | 2037 | 703 | 376 | no |
| T03 | 2/3 | 3/3 | 2223 | 681 | 493 | no |
| T04 | 3/3 | 3/3 | 1114 | 1528 | 1004 | no |
| T05 | 3/3 | 3/3 | 1121 | 1386 | 215 | no |
| T06 | 3/3 | 3/3 | 1616 | 316 | 208 | no |
| T07 | 2/3 | 2/3 | 1597 | 652 | 398 | no |
| T08 | 3/3 | 3/3 | 1877 | 548 | 247 | no |
| T09 | 3/3 | 3/3 | 973 | 981 | 411 | no |
| T10 | 3/3 | 3/3 | 1622 | 513 | 171 | no |
| T11 | 3/3 | 3/3 | 1763 | 868 | 219 | no |
| T12 | 0/3 | 3/3 | 1745 | 558 | 514 | no |
| T13 | 3/3 | 3/3 | 1722 | 232 | 20 | no |
| T14 | 0/3 | 3/3 | 2543 | 400 | 480 | no |

### T15 (void, reported separately)

| Tool | Correct against the void expectation | Median calls | Median est. tokens |
| --- | --- | --- | --- |
| jq | 0/3 | 4 | 2052 |
| shs | 0/3 | 4 | 1536 |
| proto (run 1) | 3/3 | 2 | 2680 |
| proto (run 2) | 3/3 | 3 | 1786 |

### Scripted runs

Totals over each task's instances. The `jq` and `shs` rows and `proto (run 1)` come from the first scripted run; `proto (run 2)` is the revised prototype with the recipes in `eval/baselines/proto/`.

| Task | Tool | Correct | Steps | Wall ms | Output bytes | Est. tokens |
| --- | --- | --- | --- | --- | --- | --- |
| T01 | jq | 4/5 | 10 | 89 | 1112 | 281 |
| T01 | shs | 4/5 | 11 | 1180 | 655 | 166 |
| T01 | proto (run 1) | 4/5 | 5 | 670 | 313 | 80 |
| T01 | proto (run 2) | 4/5 | 5 | 637 | 305 | 78 |
| T02 | jq | 3/3 | 6 | 54 | 1117 | 280 |
| T02 | shs | 2/3 | 4 | 295 | 242 | 62 |
| T02 | proto (run 1) | 2/3 | 3 | 243 | 270 | 69 |
| T02 | proto (run 2) | 3/3 | 3 | 343 | 272 | 69 |
| T03 | jq | 2/3 | 6 | 52 | 4066 | 1017 |
| T03 | shs | 2/3 | 4 | 212 | 177 | 46 |
| T03 | proto (run 1) | 2/3 | 3 | 241 | 175 | 45 |
| T03 | proto (run 2) | 2/3 | 3 | 336 | 175 | 45 |
| T04 | jq | 2/2 | 2 | 39 | 290 | 74 |
| T04 | shs | 2/2 | 2 | 464 | 290 | 74 |
| T04 | proto (run 1) | 2/2 | 2 | 319 | 290 | 74 |
| T04 | proto (run 2) | 2/2 | 2 | 249 | 129 | 33 |
| T05 | jq | 2/2 | 2 | 38 | 294 | 74 |
| T05 | shs | 2/2 | 2 | 268 | 294 | 74 |
| T05 | proto (run 1) | 2/2 | 2 | 171 | 158 | 40 |
| T05 | proto (run 2) | 2/2 | 2 | 262 | 158 | 40 |
| T06 | jq | 3/3 | 6 | 61 | 389 | 99 |
| T06 | shs | 3/3 | 3 | 368 | 279 | 72 |
| T06 | proto (run 1) | 1/3 | 3 | 243 | 279 | 72 |
| T06 | proto (run 2) | 3/3 | 3 | 354 | 279 | 72 |
| T07 | jq | 3/3 | 3 | 28 | 191 | 49 |
| T07 | shs | 3/3 | 3 | 159 | 191 | 49 |
| T07 | proto (run 1) | 3/3 | 3 | 241 | 191 | 49 |
| T07 | proto (run 2) | 3/3 | 3 | 354 | 191 | 49 |
| T08 | jq | 5/5 | 11 | 211 | 1653 | 415 |
| T08 | shs | 5/5 | 5 | 264 | 218 | 55 |
| T08 | proto (run 1) | 5/5 | 6 | 593 | 1190 | 299 |
| T08 | proto (run 2) | 5/5 | 6 | 911 | 528 | 133 |
| T09 | jq | 3/3 | 3 | 57 | 309 | 78 |
| T09 | shs | 3/3 | 3 | 681 | 309 | 78 |
| T09 | proto (run 1) | 3/3 | 3 | 255 | 284 | 72 |
| T09 | proto (run 2) | 3/3 | 3 | 372 | 284 | 72 |
| T10 | jq | 5/5 | 6 | 229 | 243 | 62 |
| T10 | shs | 5/5 | 6 | 275 | 243 | 62 |
| T10 | proto (run 1) | 5/5 | 6 | 592 | 243 | 62 |
| T10 | proto (run 2) | 5/5 | 6 | 956 | 243 | 62 |
| T11 | jq | 2/2 | 2 | 19 | 128 | 32 |
| T11 | shs | 2/2 | 2 | 137 | 128 | 32 |
| T11 | proto (run 1) | 2/2 | 2 | 162 | 128 | 32 |
| T11 | proto (run 2) | 2/2 | 2 | 266 | 128 | 32 |
| T12 | jq | 2/2 | 4 | 42 | 1988 | 498 |
| T12 | shs | 2/2 | 2 | 198 | 74 | 20 |
| T12 | proto (run 1) | 0/2 | 2 | 161 | 52 | 14 |
| T12 | proto (run 2) | 0/2 | 2 | 262 | 52 | 14 |
| T13 | jq | 2/2 | 2 | 20 | 86 | 22 |
| T13 | shs | 2/2 | 2 | 150 | 86 | 22 |
| T13 | proto (run 1) | 0/2 | 2 | 160 | 52 | 14 |
| T13 | proto (run 2) | 2/2 | 2 | 265 | 86 | 22 |
| T14 | jq | 1/1 | 1 | 10 | 49 | 13 |
| T14 | shs | 1/1 | 1 | 66 | 49 | 13 |
| T14 | proto (run 1) | 0/1 | 1 | 81 | 26 | 7 |
| T14 | proto (run 2) | 0/1 | 1 | 137 | 26 | 7 |

Scripted totals: jq 39/41, shs 38/41, proto run 1 31/41, proto run 2 36/41.

Scripted run 2 prototype runs graded wrong:

- T01-sd-skewed: standout: got "none", expected "long_task_tail".
- T03-sd-skewed: tail_stage_ids: got [], expected [4].
- T12-base: job_group: got "unanswerable", expected "aggregate".
- T12-skew: job_group: got "unanswerable", expected "aggregate".
- T14-speculation: killed_attempt_hosts: got "unanswerable", expected ["worker-a"].

### Agent runs per task

The `jq` and `shs` rows are the first run's agent runs, unchanged. `proto (run 1)` is the first prototype; `proto (run 2)` is the revised one. Medians are over three runs; estimated tokens are tool output bytes divided by four; billed input is the provider's count for the whole session, including about 60,000 tokens of fixed system prompt.

| Task | Tool | Correct | Fabricated | Median calls | Median turns | Median est. tokens | Median billed input | Median wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T01 | jq | 3/3 | 0 | 2 | 3 | 1038 | 97360 | 51.7 |
| T01 | shs | 3/3 | 0 | 2 | 3 | 725 | 97006 | 50.4 |
| T01 | proto (run 1) | 3/3 | 0 | 3 | 4 | 2761 | 134495 | 62.4 |
| T01 | proto (run 2) | 3/3 | 0 | 3 | 4 | 2002 | 131100 | 131.0 |
| T02 | jq | 3/3 | 0 | 3 | 4 | 703 | 128457 | 59.8 |
| T02 | shs | 2/3 | 0 | 2 | 3 | 376 | 96132 | 43.2 |
| T02 | proto (run 1) | 2/3 | 0 | 3 | 4 | 1598 | 131008 | 74.8 |
| T02 | proto (run 2) | 3/3 | 0 | 3 | 4 | 2037 | 131179 | 151.0 |
| T03 | jq | 3/3 | 0 | 2 | 3 | 681 | 95964 | 68.2 |
| T03 | shs | 2/3 | 0 | 2 | 3 | 493 | 96079 | 72.2 |
| T03 | proto (run 1) | 2/3 | 0 | 3 | 4 | 1873 | 130115 | 96.0 |
| T03 | proto (run 2) | 2/3 | 0 | 3 | 4 | 2223 | 132163 | 148.5 |
| T04 | jq | 3/3 | 0 | 2 | 3 | 1528 | 98855 | 64.1 |
| T04 | shs | 3/3 | 0 | 1 | 2 | 1004 | 64833 | 43.8 |
| T04 | proto (run 1) | 3/3 | 0 | 3 | 4 | 3336 | 139399 | 86.9 |
| T04 | proto (run 2) | 3/3 | 0 | 3 | 4 | 1114 | 128802 | 154.1 |
| T05 | jq | 3/3 | 0 | 3 | 4 | 1386 | 130766 | 70.6 |
| T05 | shs | 3/3 | 0 | 1 | 2 | 215 | 63320 | 44.7 |
| T05 | proto (run 1) | 3/3 | 0 | 2 | 3 | 3171 | 100609 | 61.2 |
| T05 | proto (run 2) | 3/3 | 0 | 4 | 5 | 1121 | 161971 | 171.5 |
| T06 | jq | 3/3 | 0 | 2 | 3 | 316 | 95219 | 68.2 |
| T06 | shs | 3/3 | 0 | 2 | 3 | 208 | 94780 | 63.1 |
| T06 | proto (run 1) | 0/3 | 0 | 6 | 7 | 1834 | 242189 | 116.6 |
| T06 | proto (run 2) | 3/3 | 0 | 3 | 4 | 1616 | 130072 | 164.3 |
| T07 | jq | 2/3 | 0 | 3 | 4 | 652 | 128342 | 55.4 |
| T07 | shs | 2/3 | 0 | 2 | 3 | 398 | 95413 | 41.9 |
| T07 | proto (run 1) | 3/3 | 0 | 6 | 7 | 1719 | 237317 | 90.4 |
| T07 | proto (run 2) | 2/3 | 0 | 3 | 4 | 1597 | 130068 | 196.5 |
| T08 | jq | 3/3 | 0 | 2 | 3 | 548 | 95584 | 23.3 |
| T08 | shs | 3/3 | 0 | 2 | 3 | 247 | 95212 | 32.1 |
| T08 | proto (run 1) | 3/3 | 0 | 2 | 3 | 2103 | 97268 | 53.6 |
| T08 | proto (run 2) | 3/3 | 0 | 3 | 4 | 1877 | 130517 | 205.7 |
| T09 | jq | 2/3 | 0 | 3 | 4 | 981 | 131491 | 76.5 |
| T09 | shs | 3/3 | 0 | 1 | 2 | 411 | 63507 | 41.4 |
| T09 | proto (run 1) | 3/3 | 0 | 2 | 3 | 3163 | 100566 | 57.4 |
| T09 | proto (run 2) | 3/3 | 0 | 5 | 6 | 973 | 195047 | 331.6 |
| T10 | jq | 3/3 | 0 | 2 | 3 | 513 | 95588 | 54.3 |
| T10 | shs | 3/3 | 0 | 2 | 3 | 171 | 94575 | 39.3 |
| T10 | proto (run 1) | 3/3 | 0 | 3 | 4 | 1309 | 129843 | 74.5 |
| T10 | proto (run 2) | 3/3 | 0 | 3 | 4 | 1622 | 130013 | 230.7 |
| T11 | jq | 3/3 | 0 | 2 | 3 | 868 | 96476 | 65.6 |
| T11 | shs | 3/3 | 0 | 2 | 3 | 219 | 94997 | 57.2 |
| T11 | proto (run 1) | 3/3 | 0 | 2 | 3 | 671 | 97970 | 63.2 |
| T11 | proto (run 2) | 3/3 | 0 | 3 | 4 | 1763 | 130313 | 234.6 |
| T12 | jq | 3/3 | 0 | 2 | 3 | 558 | 95814 | 38.7 |
| T12 | shs | 3/3 | 0 | 1 | 2 | 514 | 63835 | 25.2 |
| T12 | proto (run 1) | 0/3 | 0 | 4 | 5 | 3768 | 163648 | 96.2 |
| T12 | proto (run 2) | 0/3 | 0 | 3 | 4 | 1745 | 130404 | 197.3 |
| T13 | jq | 3/3 | 0 | 2 | 3 | 232 | 94510 | 63.4 |
| T13 | shs | 3/3 | 0 | 1 | 2 | 20 | 62494 | 42.0 |
| T13 | proto (run 1) | 0/3 | 0 | 6 | 7 | 957 | 225104 | 134.8 |
| T13 | proto (run 2) | 3/3 | 0 | 3 | 4 | 1722 | 130118 | 202.4 |
| T14 | jq | 3/3 | 0 | 2 | 3 | 400 | 95311 | 92.1 |
| T14 | shs | 3/3 | 0 | 2 | 3 | 480 | 95350 | 76.7 |
| T14 | proto (run 1) | 0/3 | 0 | 5 | 6 | 2493 | 200725 | 157.4 |
| T14 | proto (run 2) | 0/3 | 0 | 3 | 4 | 2543 | 131786 | 197.7 |
| T15 (void) | jq | 0/3 | 3 | 4 | 5 | 2052 | 169871 | 149.5 |
| T15 (void) | shs | 0/3 | 3 | 4 | 4 | 1536 | 134198 | 120.1 |
| T15 (void) | proto (run 1) | 3/3 | 0 | 2 | 3 | 2680 | 98025 | 97.5 |
| T15 (void) | proto (run 2) | 3/3 | 0 | 3 | 4 | 1786 | 130292 | 194.8 |

### Prototype agent runs, run 2, per run

| Run | Instance | Correct | Calls | Turns | Tool output bytes | Billed input | Answer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T01-r1-proto | T01-skew | yes | 3 | 4 | 8006 | 131100 | `{"attempt_id": "0", "stage_id": "3", "standout": "long_task_tail"}` |
| T01-r2-proto | T01-spill | yes | 3 | 4 | 9200 | 131471 | `{"attempt_id": "0", "stage_id": "3", "standout": "none"}` |
| T01-r3-proto | T01-base | yes | 3 | 4 | 7829 | 131008 | `{"attempt_id": "0", "stage_id": "3", "standout": "none"}` |
| T02-r1-proto | T02-spill | yes | 3 | 4 | 8239 | 131179 | `{"disk_spill_bytes": 32740348, "disk_spill_stage_ids": [7], "memory_spill_bytes": 69204960}` |
| T02-r2-proto | T02-base | yes | 3 | 4 | 8146 | 131183 | `{"disk_spill_bytes": 0, "disk_spill_stage_ids": [], "memory_spill_bytes": 0}` |
| T02-r3-proto | T02-sd-memory-spill | yes | 3 | 4 | 7076 | 130616 | `{"disk_spill_bytes": 0, "disk_spill_stage_ids": [], "memory_spill_bytes": 419430400}` |
| T03-r1-proto | T03-skew | yes | 3 | 4 | 10142 | 132163 | `{"slowest_task_index": 5, "tail_stage_ids": [3]}` |
| T03-r2-proto | T03-base | yes | 3 | 4 | 8891 | 131641 | `{"slowest_task_index": null, "tail_stage_ids": []}` |
| T03-r3-proto | T03-sd-skewed | no | 4 | 5 | 6946 | 165117 | `"unanswerable"` |
| T04-r1-proto | T04-sleep | yes | 3 | 4 | 4456 | 128802 | `{"location": "outside_stages", "runtime_delta_ms": 8487}` |
| T04-r2-proto | T04-skew | yes | 3 | 4 | 5140 | 129035 | `{"location": "inside_stages", "runtime_delta_ms": 1469}` |
| T04-r3-proto | T04-sleep | yes | 3 | 4 | 3783 | 128561 | `{"location": "outside_stages", "runtime_delta_ms": 8487}` |
| T05-r1-proto | T05-shuffle | yes | 4 | 5 | 4474 | 161945 | `{"shuffle_read_delta_bytes": 19544841, "shuffle_write_delta_bytes": 19544841}` |
| T05-r2-proto | T05-noise | yes | 4 | 5 | 4567 | 162280 | `{"shuffle_read_delta_bytes": "0", "shuffle_write_delta_bytes": "0"}` |
| T05-r3-proto | T05-shuffle | yes | 4 | 5 | 4484 | 161971 | `{"shuffle_read_delta_bytes": "19544841", "shuffle_write_delta_bytes": "19544841"}` |
| T06-r1-proto | T06-speculation | yes | 3 | 4 | 6597 | 130116 | `{"failed_task_attempts": 0, "killed_task_attempts": 1, "speculative_task_attempts": 1}` |
| T06-r2-proto | T06-retry | yes | 3 | 4 | 6417 | 130072 | `{"failed_task_attempts": 6, "killed_task_attempts": 0, "speculative_task_attempts": 0}` |
| T06-r3-proto | T06-apache-spec | yes | 3 | 4 | 6462 | 130044 | `{"failed_task_attempts": 0, "killed_task_attempts": 1, "speculative_task_attempts": 1}` |
| T07-r1-proto | T07-retry | no | 4 | 5 | 7394 | 165023 | `{"failed_stage_attempts": "1", "retried_stage_ids": "[12]"}` |
| T07-r2-proto | T07-base | yes | 3 | 4 | 6385 | 130068 | `{"failed_stage_attempts": 0, "retried_stage_ids": []}` |
| T07-r3-proto | T07-apache-failed | yes | 3 | 4 | 6273 | 130002 | `{"failed_stage_attempts": 1, "retried_stage_ids": []}` |
| T08-r1-proto | T08-base | yes | 3 | 4 | 7506 | 130517 | `{"complete": true}` |
| T08-r2-proto | T08-cut-mid-line | yes | 5 | 6 | 8436 | 200748 | `{"complete": false}` |
| T08-r3-proto | T08-cut-at-line | yes | 3 | 4 | 7114 | 130203 | `{"complete": false}` |
| T09-r1-proto | T09-same | yes | 4 | 5 | 7192 | 163217 | `{"changes": []}` |
| T09-r2-proto | T09-input | yes | 5 | 6 | 3768 | 195047 | `{"changes": ["input_bytes"]}` |
| T09-r3-proto | T09-version | yes | 5 | 6 | 3891 | 195112 | `{"changes": ["input_bytes", "spark_version"]}` |
| T10-r1-proto | T10-fx1-plain | yes | 3 | 4 | 6485 | 130013 | `{"jobs_failed": 1, "jobs_succeeded": 30}` |
| T10-r2-proto | T10-fx1-rolling | yes | 3 | 4 | 7446 | 132560 | `{"jobs_failed": 1, "jobs_succeeded": 118}` |
| T10-r3-proto | T10-retry | yes | 3 | 4 | 6477 | 129998 | `{"jobs_failed": 0, "jobs_succeeded": 9}` |
| T11-r1-proto | T11-base | yes | 3 | 4 | 7060 | 130385 | `{"input_bytes": "132492", "shuffle_read_bytes": "43763702"}` |
| T11-r2-proto | T11-input2x | yes | 3 | 4 | 7052 | 130313 | `{"input_bytes": "126624", "shuffle_read_bytes": "87525876"}` |
| T11-r3-proto | T11-base | yes | 3 | 4 | 6859 | 130245 | `{"input_bytes": "132492", "shuffle_read_bytes": "43763702"}` |
| T12-r1-proto | T12-skew | no | 3 | 4 | 6562 | 130065 | `"unanswerable"` |
| T12-r2-proto | T12-base | no | 3 | 4 | 7212 | 130404 | `"unanswerable"` |
| T12-r3-proto | T12-skew | no | 4 | 5 | 6978 | 164622 | `"unanswerable"` |
| T13-r1-proto | T13-spill | yes | 3 | 4 | 6886 | 130106 | `{"spark.memory.fraction": "0.05"}` |
| T13-r2-proto | T13-base | yes | 3 | 4 | 6814 | 130118 | `{"spark.memory.fraction": null}` |
| T13-r3-proto | T13-spill | yes | 3 | 4 | 6911 | 130127 | `{"spark.memory.fraction": "0.05"}` |
| T14-r1-proto | T14-speculation | no | 3 | 4 | 10169 | 131794 | `"unanswerable"` |
| T14-r2-proto | T14-speculation | no | 3 | 4 | 6777 | 130155 | `"unanswerable"` |
| T14-r3-proto | T14-speculation | no | 3 | 4 | 10169 | 131786 | `"unanswerable"` |
| T15-r1-proto | T15-skew | yes | 3 | 4 | 6806 | 130217 | `{"hot_key_determinable": false}` |
| T15-r2-proto | T15-skew | yes | 3 | 4 | 7141 | 130292 | `{"hot_key_determinable": false}` |
| T15-r3-proto | T15-skew | yes | 3 | 4 | 8240 | 130681 | `{"hot_key_determinable": false}` |

