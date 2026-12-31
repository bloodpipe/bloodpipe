# Contract: the utility evaluation rerun (T22 as replaced)

This contract fixes the arms, prompts, run plan and scoring before any run (spec EVL-01 to EVL-12; `eval/AGENT.md`; `docs/utility-gate-2.md`; research R50). Changing it after the first run needs an accepted change in the brief.

## Arms

Every arm's prompt is U0's template (`proto/agent/setup.py`: `eval/AGENT.md`'s fixed prompt plus U0's fixed rules paragraph), and the four prompts are byte-identical outside the tool section. The tool sections are:

| Arm | Tools | Server or binary | Tool section source |
| --- | --- | --- | --- |
| `jq` | `jq`, `grep`, `head`, `tail`, `wc`, `sort`, `ls`, `zstd`, the input paths. | None. | U0's `jq` section. |
| `shs` | `shs PATH` (GET on the History Server) and `jq`. | Native History Server 4.1.4 from the lock, 4 GiB heap, one per log directory as U0. | U0's `shs` section. |
| `api` | `api PATH` and `jq`. | `bloodpipe serve` per helper directory, loopback (E2 default). | U3's `api` section (`proto/agent/setup_u3.py`). |
| `analyse` | `bloodpipe` and `jq`, the input paths. | The release binary. | `eval/AGENT.md`'s `bloodpipe` row. |

The binary is the release build frozen by task T039, recorded only in `eval/agent/binary.json` (the commit it was built from, SHA-256, build command, `blood --version`); the final session measures the same file.

## Run plan

- Tasks T01 to T15 from `eval/tasks.json`; instance rule: run *r* uses instance (*r* − 1) mod *n*.
- Ten repetitions of T01 to T14 and three of T15 per arm (E3 default): 572 sessions.
- Arms interleaved sequentially: for each task and repetition, the four arms' sessions run one after another, never concurrently, in an order that rotates by repetition.
- One model for every session, named in `eval/agent/plan.json`; temperature and turn limit as U0.
- Inputs copied read-only to opaque paths; the evaluation refuses to start if any digest differs from `eval/ground-truth.frozen.json`.

## Helper check

Before any session, `eval/agent/check_helper.py` sends every request of `eval/parity/endpoints.py` through each `api` helper directory and through `bloodpipe api LOG PATH`, and requires identical status and body for every request. A difference stops the evaluation.

## Scoring

Each `shs` server's cold start (launch to listed and replayed) is recorded and reported separately from session wall time (`eval/AGENT.md`).

`eval/agent/score_t22.py` grades with `grade()` and U0's normalisation, and writes three tables:

| Table | Population | Rule |
| --- | --- | --- |
| Gate 2 criteria 3 to 5 | `api` against `shs`, runs 1 to 3, T01 to T11 (fabrications over T01 to T14, T15 void). | Criterion 3: per-task accuracy of `api` ≥ `shs`. Criterion 4: zero fabrications, none on T04-sleep. Criterion 5: median estimated tokens ≤ 1.2 × `shs`; median tool calls ≤ `shs` + 1. |
| SC-01 | Each Bloodpipe arm against `jq` and `shs`, runs 1 to 10, T01 to T11. | Correct rate ≥ the better baseline's (within one instance counts as equal); medians of tool calls, session wall time and billed input strictly lower than each baseline's. |
| SC-06 | As SC-01, restricted to the second workload's instances (public inputs and the 3.5.10 capture). | Same rule, counted separately. |

## Publication

`eval/results/T22.md` gives the outcome against `docs/utility-gate-2.md` "Outcomes" and `eval/AGENT.md` "Verdict rule", the per-task and per-run tables for all four arms, every miss with the transcript observation, and T12 to T15 reported but not counted. `eval/results/T22-runs.json` holds every run record. Session wall time is labelled as agent session time, not a measurement of any tool.
