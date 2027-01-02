# Bloodpipe: agent instructions

Bloodpipe is a native, offline CLI written in Blood. It reads Spark event logs
and reports where a run spent its time and what changed between two runs. Read
`docs/brief.md`, the master brief, before anything else. It is the
specification; when this file and the brief disagree, the brief wins.

## Workflow: GitHub Spec Kit

The project uses Spec Kit 1.5.1 with the opencode integration. The commands
are in `.opencode/commands/speckit.*.md`, and the constitution is in
`.specify/memory/constitution.md`.

- Slice 000 (M0) is a feasibility spike and does not go through Spec Kit. Its
  evidence goes under `spikes/` and its decisions under `docs/decisions/`.
- Every later slice is a Spec Kit feature under `specs/NNN-name/`, run in order:
  `/speckit.specify`, `/speckit.clarify`, `/speckit.plan`, `/speckit.tasks`,
  `/speckit.analyze`, and `/speckit.implement`. Brief section 17 gives the
  prompts.
- A feature spec names the brief revision it follows and keeps the brief's
  requirement IDs (FR, AC, SC, V, T).
- Never change behaviour away from the brief without first recording an
  accepted change at the top of `docs/brief.md`.

`docs/plan.md` tracks every task, its dependencies, and its status.

## Blood

Blood is newer than most models' training data, so write it from the docs, not
from memory:

- Read `~/.blood/toolchains/v0.0.26/share/skill/SKILL.md` and its
  `references/` (`language.md`, `traps.md`, `errors.md`, `packages.md`) before
  writing Blood.
- Run `blood guide` for syntax, `blood guide std` for typed stdlib signatures,
  and `blood guide list` for all topics.
- Before writing a helper, search for an existing one with `blood pkg search
  <kw>` and `blood map --sig 'std.*<kw>*'`.
- Inner loop: edit, then `blood test`. Finish gate: `blood check`, `blood lint`,
  and `blood build`.
- Before every push, run `blood --frozen lint` in each package that CI lints
  (`PACKAGES` in `.github/workflows/ci.yml`: `.` and every spike), not only
  in `.`. CI fails on any warning; advice does not fail it.
- The pinned toolchain is in `BLOOD_VERSION`. Put `~/.blood/bin` on `PATH`.

## Testing

- Expected outputs never come from Bloodpipe itself. They come from hand-checked
  vectors (brief section 12) and an independent reference reducer that is not
  written in Blood.
- Tests run offline. Fetching public fixtures is an opt-in script, separate
  from the test run.
- Spark captures are generated in pinned containers, never on the host JVM.
- Never run the full `tests/run.py` locally; it takes over an hour on a shared
  machine. Locally, run `blood check`, `blood lint` in every package CI lints,
  `blood test`, `blood build`, and only the suites a change touches. CI runs
  the full suite on every pull request push, split into shards
  (`tests/run.py --shard K/N`: five on macOS, two on Linux).
- A new suite goes into `SUITES` and into one shard of every split in
  `tests/run.py` `SHARDS`; otherwise every run fails. `api/test_cases.py` is
  cut into parts (`api/test_cases.py K/M`, its own `--shard`, which splits by
  case and response). Rebalance the shards from the `(N s)` time CI prints
  for each suite. `tests/run_tests.py` and `tests/api/shard_tests.py` check
  the shard lists.
- CI skips a push or pull request that changes only `docs/`,
  `eval/results/` or Markdown outside `specs/`. A file a check reads must be
  listed in `ci.yml`'s `paths`, as `eval/results/002-v09.md` is.
- For a pull request, GitHub applies `paths` to the pull request's whole diff
  against `main`, not to the latest push. So a docs-only push to a pull
  request that also changes code starts a full run and cancels the running
  one. Put docs in the same push as the code, or push them after the run you
  need has finished.
- Pushes and pull requests run the macOS jobs on `macos-26`; scheduled and
  dispatched runs use `macos-15`, and `release.yml` proves the macOS 15.0
  minimum.
- A pull request push cancels that branch's running CI. If you hold a commit
  that replaces the code under test, push it now rather than waiting for the
  older run to finish. Otherwise batch commits so CI runs once on the commit
  that will merge.
- Untimed scale checks (ceilings, scratch, memory) use `--warm 2`. Only the
  published comparison in slice 004 uses the full repetition protocol.

## Public repository rules

This repository is public, and event logs can be confidential. Never commit:

- A real event log that has not been reviewed and listed in
  `fixtures/MANIFEST`, with its source, licence, and SHA-256.
- Host names, user names, paths, application names, SQL text, or environment
  values from any log that is not synthetic.
- Credentials of any kind.

Before each commit, run `git diff --cached` and check for any of the above.
