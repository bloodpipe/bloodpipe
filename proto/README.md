# Bloodpipe prototype (U0, throwaway)

This directory is a throwaway prototype for the U0 utility gate in
`docs/utility-gate.md`. It is not the product, it is not written in Blood, and
it will be deleted after the gate. Do not build on it, test against it, or take
expected outputs from it.

## What it does

The prototype reads plain, single-file JSON Lines Spark event logs only. It
prints the brief's section 6 report for `analyse` and the section 7 result for
`diff`, with section 11 findings and section 5 exit codes:

```sh
python3 proto/bloodpipe_proto.py analyse PATH [--json] [--top N]
python3 proto/bloodpipe_proto.py diff BASELINE CANDIDATE [--json]
```

It uses the Python 3 standard library only. It was written from the brief alone
and does not import from or copy `oracle/`.

## History Server API mode (U3)

For U3 the prototype also answers the Spark History Server 4.1.4 REST API from a log, a rolling log directory, or a directory of logs, with no JVM:

```sh
python3 proto/bloodpipe_proto.py api PATH /applications/APP_ID/jobs
python3 proto/bloodpipe_proto.py serve PATH... --port 18080   # loopback only
```

The engine is in `shs_replay.py`, `shs_status.py`, `shs_sql.py`, `shs_api.py` and `shs_jackson.py`, ported from Spark's source at `v4.1.4`. The contract is `docs/shs-compatibility.md` and the parity harness is `eval/parity/`.

## Gate tooling

The `agent/` scripts ran the U0 agent arm. Results are in `eval/results/U0.md`:

- `agent/setup.py` writes the fixed run plan, the opaque read-only input copies and the prompts.
- `agent/shs_up.py` starts and stops the History Server through `eval/run.py`'s own lifecycle.
- `agent/measure.py` reads each subagent session read-only from opencode's store, then grades it.
- `agent/score.py` applies `docs/utility-gate.md`.

Working files go under the gitignored `.work/`.

## Known gaps

The prototype deliberately leaves out the following:

- Zstandard, rolling directories, compaction and vendor formats; it rejects them with exit 3.
- `--strict`, `check`, `tui`, resource ceilings other than 64-bit overflow, and temporary storage.
- A finite, reviewed warning-code registry; the codes here are provisional.
- Identifier typing: `stage_id`, `attempt_id` and `task_id` are emitted as strings, and task `index` and `attempt` as integers. The brief leaves this to slice 001.

## Sanity checks

To regenerate the section 12 vectors from the brief's prose, run:

```sh
python3 proto/make_vectors.py proto/vectors
```

The checks run on 29 December 2026 gave these results:

| Input | Result |
| --- | --- |
| Section 6 idle example | Byte-identical to the brief's JSON once whitespace is removed, except `tool_version`. |
| B | 12000 ms, stage 7.0 9000 ms, executor run 15000 ms, 800 shuffle bytes, 4096 disk spill bytes, median 1000, max 8000, ratio 8.00, `DISK_SPILL` and `LONG_TASK_TAIL` only. |
| B against C | Runtime +3000 ms (+25.00%); every stage and metric delta zero; status complete, exit 0. |
| R | Nine terminal attempts, eight duration samples, 900 shuffle bytes, median 1000. |
| D | As R, plus one `DUPLICATE_EVENT` warning; still complete. |
| M | Seven shuffle samples, null shuffle total, null shuffle delta against B, runtime still 12000. |
| FX1 Spark 4.1.4 plain capture | Complete; 31 jobs with job 22 failed, matching FX1's recorded job status; runtime, task outcomes, shuffle read and executor run time match an ad hoc recount. |
