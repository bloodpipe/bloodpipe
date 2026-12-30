# Utility gate (U0)

This file fixes the pass and fail criteria for the prototype utility gate
before any run. It was committed before the prototype existed. Changing it
after a run starts needs an accepted change at the top of `docs/brief.md` that
says why, and the original criteria stay in git history.

## What is compared

Each U1 task is attempted with four tools:

- **jq:** `jq`, `grep`, and other shell tools over the raw event log.
- **SHS:** the Spark History Server REST API, in the pinned container.
- **Prototype:** the throwaway Python prototype under `proto/`, which prints
  the section 6 report for `analyse` and the section 7 result for `diff`.
- **Bloodpipe:** added later, once slice 001 builds a binary. It is not part
  of this gate.

## Who attempts the tasks

- **Scripted runs:** the shortest correct recipe per tool and task, written by
  hand. These measure steps, wall time, and output bytes.
- **Agent runs:** a coding agent with a fixed prompt and only one tool
  available per run. Each task and tool pair runs three times. The agent is
  told nothing about the ground truth.

## Measures

For each task and tool:

- **Correct:** the answer matches the ground truth recorded in U1 before any
  run. A partly correct answer counts as wrong.
- **Fabricated attribution:** the answer blames a stage, metric, or cause the
  ground truth contradicts, such as blaming the stage in section 12's
  candidate C.
- **Tool calls and turns** for agent runs.
- **Input tokens** the agent read from tool output.
- **Wall time**, with the History Server's cold start reported separately.

## Pass criteria

The prototype passes only if all of these hold across the task set:

1. **Never less correct:** on no task is the prototype's agent accuracy lower
   than the best baseline's.
2. **Fewer fabrications:** the prototype has no more fabricated attributions
   than the best baseline, and none on the section 12 candidate C task.
3. **Clearly cheaper on the core tasks:** on the "where did the time go" and
   "what changed" tasks, the prototype's median agent input tokens are at most
   half of the best baseline's, or its median tool calls are at most half.
4. **Wins overall:** the prototype is strictly better than every baseline,
   on correctness or on cost at equal correctness, on at least 60% of tasks.

## Fail outcomes

- **Fails criterion 1 or 2:** stop slice 001 before implement. The report
  format misleads, so revise the brief's report contract first.
- **Passes 1 and 2 but fails 3 or 4:** the idea is correct but not worth a
  product. Record the result and propose a smaller scope, such as published
  `jq` recipes plus the reference script, for the owner to decide.
- **Passes all four:** slice 001 proceeds to implement.

## Honesty rules

- Every result is published, including tasks where the prototype loses.
- Tasks where U1 expects no benefit stay in the set.
- The prototype never supplies expected outputs. Ground truth comes only from
  how each case was built and from the brief.

## Accepted correction, 30 December 2026

The first run (`eval/results/U0.md`) exposed two defects in this gate, recorded
here with the owner's approval. The text above is unchanged and stays in force
except as follows.

- **Criterion 1 contradicted the honesty rules.** T12 to T14 ask for job
  groups, configuration values and host names, which the brief excludes for
  privacy, so no conformant prototype could pass criterion 1. From the second
  run, criterion 1 applies to every task except T12 to T14. Those three stay in
  the set, are still run for every tool, and their results stay published and
  count in criterion 4.
- **T15's ground truth was wrong for its capture.** The generating SQL
  expression in the log determines the hot key. T15 is void for every tool in
  both runs; its runs stay published.

The first run's result stands as a fail. The second run uses the revised
report contract from the accepted changes at the top of `docs/brief.md`, a
prototype updated to it, and the same baseline runs, tasks, instances, prompt,
and run count.
