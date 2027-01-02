# Changelog

This file records every notable change to Bloodpipe. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html). Each
release's notes on GitHub are its section here.

## [Unreleased]

<!-- Release preparation renames this section to "## [X.Y.Z] - YYYY-MM-DD" on
the release day and opens a new, empty [Unreleased] section above it. -->

## [0.2.1] - 2027-01-02

### Added

- `bloodpipe demo` runs `diff` and `check` with no input on two example Spark
  event logs built into the binary (the project's synthetic, hand-checked test
  vectors, under the MIT licence). It prints `diff --summary`, then `check
  --summary --comparable --max-runtime-increase-pct 10`: the candidate took
  15 s against the baseline's 12 s (+25%), a breach where a 10% limit is set,
  with stage-covered time unchanged at 9 s and all 3 extra seconds outside
  every stage. The simulated `check` exits 5; `demo` itself exits 0. Its
  temporary files are private and removed on every exit.
- The README embeds a reproducible 17-second terminal recording of `diff
  --summary` and `tui` on those vectors, at `docs/brand/demo.gif` and
  `docs/brand/demo.mp4`; `docs/brand/demo.tape` and
  `docs/brand/record-demo.sh` rebuild it with VHS and ffmpeg.

## [0.2.0] - 2027-01-02

Release 0.2.0 adds `check` and `tui`, work per unit of input, and a
multi-threaded replay for `api` and `serve`.

### Added

- `bloodpipe check BASELINE CANDIDATE` applies an explicit regression policy
  to `diff`'s comparison: the required `--max-runtime-increase-pct` and the
  optional `--max-stage-covered-increase-pct`, `--max-disk-spill-increase-pct`,
  `--max-disk-spill-increase-bytes` and `--max-failed-attempts-increase`,
  compared exactly (strictly greater breaches). It gives a verdict only with
  the user's `--comparable` assertion and when both reports are complete,
  nothing detected differs, and each run has a successful job and no failed
  one; otherwise it is inconclusive and lists every reason. Exit 0 pass,
  5 breach, 4 inconclusive. `--strict`, `--summary` and `--fields` work as for
  `diff`.
- `bloodpipe tui PATH` explores one run in the terminal, read-only: a fixed
  header with coverage, wall time, jobs, warnings and the active sort and
  filter, then every stage attempt, sortable by duration, shuffle read or disk
  spill (`s`), filtered to those with failures (`f`), with each one's metrics,
  findings and five slowest tasks (Enter), the warnings (`w`) and help (`?`).
  It reads the log as `analyse` does behind a loading screen with the logo,
  leaves mouse reporting off, draws nothing from the log but numbers,
  registry codes and the validated Spark version, and restores the terminal
  on every exit, leaving nothing on it. Colour, from the brand palette, marks
  status, finding codes and each view's header bar; it follows the terminal
  (true colour, 256 or 16 colours), and `--no-color` or `NO_COLOR` turns it
  off; nothing depends on it. In Chinese, Japanese and Korean locales the
  logo is a one-line wordmark. `q` exits 0 for a complete report and 4 for a
  partial one; Ctrl-C exits 130.
- `NOT_A_TERMINAL` (exit 2): `tui` refuses when standard input or output is
  not a terminal, or `TERM` is unset or `dumb`, and suggests `analyse`.

- Recipes for CI and coding agents: `recipes/check-gate.sh` (advisory or
  enforcing, no false pass on any exit code or a cut document), a GitHub
  Actions example and an OpenCode recipe.
- Work per unit of input (slice 011): the full `analyse` report gains
  `efficiency`, six ratios of the run's totals to the input bytes it read
  (retries included, never a dataset size): wall, executor run and executor
  CPU time in milliseconds per decimal GB, and shuffle read, shuffle write
  and disk spill bytes per input byte. Each is exact to two places, or null
  with a reason (`MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`,
  `MISSING_METRIC`, `INCOMPLETE_METRIC`). The full `diff` report gains
  `efficiency_deltas`, computed from the exact ratios; it changes no
  comparability reason, so `INPUT_BYTES_CHANGED` stays and a partial input
  still makes the comparison inconclusive. Text mode shows both; the
  `--summary` views are unchanged.

### Changed

- JSON output moves to report schema 1.4, published in `schema/` beside 1.0
  to 1.3. Schema 1.3 (slice 011) adds `efficiency` and `efficiency_deltas` to
  1.2; schema 1.4 (slice 005) adds command `check`, status `breach`, the
  `policy` object, and the registry codes `COMPARABLE_NOT_ASSERTED`,
  `NO_SUCCESSFUL_JOB` and `FAILED_JOB`.
- `bloodpipe api` and `bloodpipe serve` parse and decode a log's lines on up
  to four worker threads while one thread applies them in line order, so a
  large log's first full answer comes sooner. Every answer is byte for byte
  the same at any worker count. Blood's `BLOOD_THREADS` sets the thread pool;
  `BLOOD_THREADS=1` keeps everything on one thread (slice 014, ADR 0012).
- `bloodpipe api` answers `/version`, `/applications`, one application, one
  attempt and the `/logs` routes from the log's listing lines alone, as the
  History Server does. A log whose other lines go beyond a nesting-depth or
  arithmetic limit is now listed and its logs downloadable, as the History
  Server lists it; every other route still refuses it (specification
  API-16).
- Less work per task and per SQL metric update while replaying.
- New tagline: "Debug Spark jobs without standing up a History Server.", in
  the README banner, the social preview and the brand notes; the Homebrew
  description is now "Debug Spark jobs from their event logs, without a
  History Server".

### Fixed

- `bloodpipe diff` and `bloodpipe check` no longer hold more memory than
  `analyse` of either input: at 1,000,000 task attempts, `check` peaked at
  220.7 MiB against `analyse`'s 206.3 MiB, and now at 154.0 MiB against
  154.0 MiB. The task store's sorter buffers are made once at full size and
  reused, within one input and from the baseline to the candidate, instead of
  growing by doubling and being allocated again for each input. `analyse`
  holds less too (84.1 MiB to 57.3 MiB at 100,000 attempts); answers are
  unchanged (ADR 0004, amendment of 2 January 2027).
- `bloodpipe api` and `bloodpipe serve` no longer run out of scratch space on
  a log whose tasks are all in one stage of one SQL execution: 10 million
  task attempts in one stage were refused with `RESOURCE_LIMIT` at the
  4 GiB scratch budget. SQL metric updates are no longer copied just before
  they are discarded, and the sorted runs they spill to are stored compactly;
  answers are unchanged (ADR 0009, amendment of 1 January 2027).
- A rolling directory whose segment changed after Bloodpipe listed the
  directory, but before it checked that segment's codec, was refused with
  `INPUT_CHANGED` and no report. Reading now stops before the changed
  segment, as it does for a segment that changes later: the segments before
  it are read, none after it, and the report is partial with
  `INPUT_CHANGED` (exit 4 for `analyse` and `diff`).
- If a rolling directory's first segment changed before any of it was read,
  `analyse` and `diff` ended with `NO_USABLE_EVENTS`, which hid the cause.
  They now end with the `INPUT_CHANGED` error.
- A rolling directory given through a symbolic link that was retargeted
  while Bloodpipe read it could be listed from one directory and read from
  another. Bloodpipe now resolves the directory once and reads only the
  directory it opened. A retarget before any event is read ends the run with
  the `INPUT_CHANGED` error; one during reading lets the read finish on the
  opened directory, and the report is partial with `INPUT_CHANGED`.

## [0.1.1] - 2027-01-01

The first release. Version 0.1.0 is skipped and never released: test runs of
the release workflow left permanent public build attestations on files named
`bloodpipe-0.1.0-<target>.tar.gz`, so no released file may share that name.
The release workflow refuses a `v0.1.0` tag.

### Added

- `bloodpipe analyse PATH` reports where one Spark application attempt spent
  its time: wall time split into stage-covered, busy, idle and outside-stage
  time, job and task outcomes, resource totals, the longest stage attempts
  (`--top N`, default 5), and findings with the counters behind them:
  `LONG_TASK_TAIL`, `SHUFFLE_READ_TAIL`, `DISK_SPILL` and `FAILED_ATTEMPTS`.
- `bloodpipe diff BASELINE CANDIDATE` compares two runs: directional deltas
  with both values, and the reasons the runs might not be comparable, such as
  `VERSION_CHANGED`, `SETTINGS_CHANGED` or `PARTIAL_INPUT`. Stage IDs are
  never matched across runs.
- `bloodpipe api PATH ENDPOINT` prints the Spark History Server's `/api/v1`
  answer for one endpoint, byte for byte as the pinned History Server 4.1.4
  answers the same log, with no server and no Java.
- `bloodpipe serve [--port N] [--bind ADDR]... PATH...` answers the Spark
  History Server REST API (`/api/v1`) over HTTP, on loopback only (127.0.0.1
  and ::1 by default), with the pinned History Server's status codes, headers
  and bodies, so existing History Server clients work unchanged. An input the
  History Server cannot load is left out of the listing, with a note. It
  loads each PATH once, never re-reads it, runs in the foreground and stops on
  Ctrl-C (exit 130) or SIGTERM (exit 143) after letting open answers finish
  for up to 5 seconds.
- Rolling and compressed inputs: a single event file plain or compressed with
  Zstandard, gzip, LZ4, Snappy or LZF, recognised from its content; a Spark
  rolling directory, including a compacted one; a Databricks classic rollover
  directory, ordered by its metadata records; and a ZIP holding any of these,
  such as a History Server `/logs` download.
- JSON output (`--json`) under report schema 1.2, published in `schema/`, with
  a short summary view (`--summary`) for agents and `--fields` to select
  top-level result keys.
- Damaged, incomplete and in-progress inputs are reported as partial (exit 4)
  with the first occurrence of each defect; `--strict` refuses them instead
  (exit 3).
- Distinct exit codes from brief section 5, fixed resource ceilings (exit 6),
  and byte-identical output whatever the locale, time zone or terminal width.
- Release channels: GitHub Releases with SHA-256 checksums and build
  provenance attestations bound to the release tag, `install.sh`, and the
  Homebrew tap `haemodynamics/tap`.

### Fixed

- `api` and `serve`: for a SQL execution without a plan graph, such as one
  known only from a job's `spark.sql.execution.id`, the SQL list and the
  execution answered 200 where the History Server answers 404 `no such app`.
  They now answer as the History Server does. The fix shipped with slice
  001c (pull request #4, task T047; `eval/results/001c-parity.md`). Slice
  004's comparison of fetched real-world logs independently found the same
  defect: it caused all 5 differing responses of 33,090.

### Known limitations

- Each `api` call replays the whole log, so several separate queries of a
  large log take longer in total than the History Server's single load. To
  ask several questions, use `serve`, which loads the log once. A planned
  multi-threaded replay shortens each replay; it is not in this release.
- A log whose Zstandard frames declare a window above 8 MiB needs up to
  128.1 MiB more memory for its decoder; such logs are still read.
- `serve` loads at most 1,000,000 files across its PATHs.

[Unreleased]: https://github.com/haemodynamics/bloodpipe/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/haemodynamics/bloodpipe/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/haemodynamics/bloodpipe/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/haemodynamics/bloodpipe/releases/tag/v0.1.1
