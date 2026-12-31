# History

This file records how Bloodpipe reached its current design: the utility gates,
what failed, and what changed as a result. The README describes only the
current state.

## Timeline

* **29 December 2026:** project started from the master brief as BloodSpark,
  renamed Bloodpipe; GitHub Spec Kit and the constitution set up.
* **29 to 30 December 2026:** milestone M0 proved the risky parts in Blood
  (ADRs 0001 to 0004): the bounded reader and exact numbers, Zstandard, the
  task store, and builds on macOS and Linux.
* **30 December 2026:** utility gate 1 failed twice with a Python prototype of
  Bloodpipe's own report format ([run 1](../eval/results/U0.md),
  [run 2](../eval/results/U0-run2.md)). Agents answered most cheaply through
  the Spark History Server's REST API, which they already know.
* **30 December 2026:** Bloodpipe was reshaped to answer that API itself
  (`api`, `serve`), and utility gate 2 passed
  ([results](../eval/results/U3.md)). Spikes proved `serve` and byte-exact
  History Server JSON in Blood (ADRs 0005 and 0006).
* **31 December 2026:** slice 001a (`analyse`) was completed; 001b (`api`),
  002 (rolling and compressed inputs) and 003 (`diff` and findings) were being
  built.

## Measurements before the Blood build

Every figure below comes from the Python prototype in [`proto/`](../proto/) or from
the History Server itself, on 30 December 2026. None is a Bloodpipe performance
claim.

### Gate 2: the History Server API (passed)

Utility gate 2 ([`docs/utility-gate-2.md`](utility-gate-2.md), results in
[`eval/results/U3.md`](../eval/results/U3.md)) tested a prototype `api` mode
against the pinned History Server 4.1.4. It passed all five criteria in scope:

- **Parity:** on the 18 evaluation logs the History Server can load, 12,091 of
  12,281 responses (98.45%) were byte-identical, the other 190 were equal after
  documented normalisations (file timestamps, durations of still-running tasks,
  and HTML error pages), and none differed.
- **Logs it cannot load:** on the 2 logs the History Server rejects, the
  prototype refused with an error naming the cause and gave no answer.
- **Accuracy:** a coding agent answered 30 of 33 runs correctly with the
  prototype, the same as with the History Server (`jq` over the raw log scored
  31).
- **Cost:** median estimated tokens of tool output were 280 with the prototype
  against 386 with the History Server, at a median of 2 tool calls each.
- **Fabrications:** none, including on the case where a slowdown happens
  outside every stage.

These are three runs per task on one model, with tokens estimated as tool
output bytes divided by four. The method and every per-run result are in the
results file.

### Gate 1: Bloodpipe's own report (failed twice)

Utility gate 1 ([`docs/utility-gate.md`](utility-gate.md)) asked whether a
coding agent does better with a prototype of `analyse` and `diff` than with
`jq` or the History Server REST API, on 15 tasks whose answers were fixed before
any run. It failed:

- **Run 1** ([`eval/results/U0.md`](../eval/results/U0.md)): the prototype was less
  accurate than the best baseline on 6 of 15 tasks, mostly because the report
  left out speculative attempts, settings, job groups and hosts.
- **Run 2** ([`eval/results/U0-run2.md`](../eval/results/U0-run2.md)), after a
  revised report contract: accuracy fell short on one task, and the cost stayed
  too high, a median of 1,511 estimated tokens against 624 for the History
  Server on the core tasks. Every agent read the help text first.
- **Fabrications:** none in either run.

What it taught us: agents already know the History Server API and ask it for
the few fields they need, and a fixed summary costs more than a targeted query.
So Bloodpipe now answers that API itself, and keeps `analyse`, `diff` and
`check` for what the API does not do.

### The History Server baseline (the target)

[`bench/results/shs-baseline.md`](../bench/results/shs-baseline.md) measures the
pinned History Server on generated logs with a 2 GiB heap. These figures are
what the Blood build has to beat:

| Log | First answer from cold | JVM peak memory |
| --- | --- | --- |
| 100,000 task attempts | 6.9 s | 672 MiB |
| 1 million task attempts | 45 s | 1.5 GiB |
| 5 million task attempts | Out of heap after about 375 s; every query returned HTTP 500 | Not applicable |

Gate 2's resource criteria ask `bloodpipe api` for its first answer in a tenth
of that time and with a quarter of that memory. These are one host on one day,
with a heap smaller than a production server might get; the file lists every
limit. Bloodpipe's own numbers will be published only after the Blood build,
measured under the protocol in brief section 14.
