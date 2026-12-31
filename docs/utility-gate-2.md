# Utility gate 2 (U3)

This file fixes the pass and fail criteria for the second utility gate before
any run. It follows the accepted change at the top of `docs/brief.md` that
makes Bloodpipe answer the Spark History Server REST API. The first gate
(`docs/utility-gate.md`) failed twice; its results stay published. Changing
this file after a run starts needs an accepted change in `docs/brief.md` that
says why.

## What is compared

- **SHS:** the pinned Spark History Server 4.1.4, run natively from the pinned
  Apache Spark binary distribution on a pinned JDK 21 (U0 and U3 ran it in a
  container; slice 004 runs it natively, per the accepted changes of
  31 December 2026), queried with the `shs` helper used in U0.
- **Prototype API:** the Python prototype's `api` mode, queried with a helper
  of the same shape (`api PATH`), so the only difference an agent sees is the
  tool name.
- **jq:** U0's jq arm, reused unchanged, for reference.

## Parity criteria (scripted, no agents)

1. **Identical answers:** on every eval input the History Server loads, for
   every endpoint in `docs/shs-compatibility.md`, the prototype's JSON equals
   the History Server's after only the normalisations listed in that file. Each
   normalisation names its cause (for example a wall-clock field such as
   `lastUpdated`). At least 95% of endpoint responses must match exactly with
   no normalisation.
2. **Loads more:** the prototype answers every input the History Server loads,
   and reports a clear error, never a wrong answer, on inputs it cannot.

## Agent criteria (same tasks, prompt, instances and run count as U0)

3. **Never less correct than SHS:** on T01 to T11, the prototype API arm's
   accuracy is at least the SHS arm's on every task.
4. **No fabrications:** zero fabricated attributions, and none on candidate C.
5. **Cost parity:** on T01 to T11, the prototype API arm's median estimated
   tokens are at most 1.2 times the SHS arm's, and its median tool calls at most
   the SHS arm's plus one.

## Resource criteria (Blood build, later)

These apply to the Blood implementation, not the prototype, and are checked
in slice 004 under brief section 14:

6. **Startup:** `bloodpipe api` answers its first query in at most a tenth of
   the History Server's cold start to the same answer.
7. **Memory:** peak memory at most a quarter of the History Server's for the
   same log and queries.

## Outcomes

- **Criteria 1 to 5 pass:** the reshaped slice 001 proceeds to specify and
  implement.
- **Parity fails:** fix the prototype or record the difference with its cause
  in `docs/shs-compatibility.md`, then rerun parity only.
- **Agent criteria fail:** report for the owner to decide; do not tune and
  rerun without an accepted change.
- **Resource criteria fail in slice 004:** narrow the published claims, as
  brief section 14 requires.

## Honesty rules

- Every result is published, including losses.
- The prototype never supplies expected outputs. Parity expectations come from
  the History Server itself; task ground truth stays frozen in U1.
