# Bloodpipe Constitution

## Core Principles

Each principle cites the governing sections of the master brief (`docs/brief.md`, "§").
A principle's **Check** line is the test that `/speckit.plan` applies in its Constitution Check
and that `/speckit.analyze` applies to tasks.

### I. Offline operation

- The binary MUST NOT open network connections, resolve remote references, download
  dependencies, check for updates, or send analytics at run time (§2, §13).
- Inputs MUST be local paths only. URLs, stdin, devices and nested archives are rejected in v1
  (§5).
- The program MUST NOT shell out to an external decoder or any other process at run time (§9 M0
  item 3, §13).
- The normal test run MUST work with the network disabled. Fetching public fixtures is a separate,
  opt-in script (§13, §15).
- The product MUST NOT ship a cloud client, credentials handling, an MCP service, an embedded LLM,
  or a persistent background process through M4 (§2).
- **Exception for `serve`:** `bloodpipe serve` MAY listen for HTTP on a loopback address only, in
  the foreground, read-only, while the user keeps it running. It MUST NOT bind a non-loopback
  address, make outbound connections, or start in the background (accepted change of
  30 December 2026, the History Server REST API). Every other command opens no socket.

**Check**: the plan lists no network, process-spawning or remote-storage dependency other than
`serve`'s loopback listener, and the feature's tests include an offline run with the network
disabled and a read-only input directory, plus, for `serve`, a test that it refuses a
non-loopback bind.

### II. Input privacy and public-repository hygiene

- Logs are untrusted and potentially confidential. Inputs MUST be opened read-only, with
  descriptor-based checks against symlink substitution where the platform allows (§13).
- Input strings MUST NOT be executed, interpolated into a shell, or expanded as environment
  variables (§13).
- Only approved keys in their correct parent object are decoded. Raw environment updates,
  arbitrary properties and SQL descriptions MUST NOT be captured (§10).
- Output of `analyse`, `diff`, `check` and `tui` MUST exclude SQL text, application names, host
  names, user names, environment values other than the fixed allowlist of performance settings
  in the brief's accepted change of 30 December 2026 (each shown only when it is a plain number,
  size or boolean), stack traces, literal paths, archive member names and raw identifiers other
  than numeric job, stage and task IDs.
- **Exception for `api` and `serve`:** these return what the pinned Spark History Server returns
  for the same log, field for field, as `docs/shs-compatibility.md` defines, because the user
  asks for that data on their own machine (accepted change of 30 December 2026). They still
  apply every other rule here: read-only inputs, no execution of input strings, safe errors, and
  no terminal output of untrusted text.
  Untrusted text is displayed only from an allowlist, so terminal escapes never reach the
  terminal (§6, §10, §13).
- Errors MUST carry a stable code and a safe message, never a raw parser exception or an event
  payload (§5, §6, §10).
- Temporary storage MUST be a private, owner-only, exclusively created directory holding only
  projected fields, cleaned up on success, error and catchable termination. The program MUST
  NOT scan for or remove neighbouring files (§13).
- The product MUST NOT collect usage data (§3 SC-06, §13). An agent recipe MUST NOT upload a
  log (§7).
- This repository is public. A real event log MUST NOT be committed unless it has been reviewed
  and listed in `fixtures/MANIFEST` with its source, licence and SHA-256 (§15). Host names, user
  names, paths, application names, SQL text and environment values from any non-synthetic log,
  and credentials of any kind, MUST NOT be committed anywhere: code, fixtures, snapshots,
  specs, issues or commit messages. Every commit is preceded by a review of `git diff --cached`.
- **Exception for `api` and `serve` (widened):** for these commands, bullet 3 ("Only approved keys in their correct parent object are decoded. Raw environment updates, arbitrary properties and SQL descriptions MUST NOT be captured") is replaced by: they decode the fields the pinned History Server's store keeps, as `docs/shs-compatibility.md` derives them and the feature's data model lists them, hold them only in memory and in the private scratch directory, and write them only in answer bodies. The sentence "Untrusted text is displayed only from an allowlist, so terminal escapes never reach the terminal" is replaced by: Bloodpipe's own messages carry no input text, and when standard output is a terminal, a body that holds a C0 control other than TAB and LF, DEL, a C1 control (U+0080 to U+009F), or a ZIP is refused before its first byte. Bullet 7's "holding only projected fields" means, for these commands, the fields the History Server's store keeps.

**Check**: the plan names every decoded field and every emitted text field; the tests include the
V07 fake-secret and ANSI-control cases for each untrusted text field the feature touches; every
new fixture has a manifest entry or is synthetic.

### III. Exact measured counters

- Counters MUST use checked, non-negative 64-bit input integers with wider checked accumulators,
  or an equivalent exact implementation. Every subtraction is validated before use. Overflow
  returns exit 6 (§11).
- Lossy numeric conversion is rejected, including integers above 2^53 (§9 M0 item 2, §10).
- Each metric MUST follow the formula, source field and scope in the §11 dictionary. Task resource
  totals come only from `SparkListenerTaskEnd`. Cumulative executor or SQL updates are never added
  (§10, §11).
- Task metrics for a stage attempt are counted once, however many jobs reference it. Stage
  durations are never summed into application time (§4 AC-02, §11).
- Duration statistics use one successful timed attempt per task index per stage attempt, chosen
  by the §11 rule. Resource totals retain every distinct terminal attempt (§11).
- Medians are exact, including half milliseconds. Ratios and percentages are decimal strings
  rounded half away from zero to two places; policy comparisons use checked integer arithmetic in
  hundredths of a percentage point and never compare rounded display values (§6, §7, §11).
- Findings are observations with quantified evidence. They MUST NOT assert a root cause or
  promise savings (§11).
- **Exception for `api` and `serve`:** their answers follow the History Server's derivations in `docs/shs-compatibility.md`, so for these commands:
  - In bullet 1, "non-negative" does not apply: input integers are Spark's signed `Int` and `Long` values (for example a `Partition ID` of -1 and the negated metrics Spark stores for unsuccessful tasks). Checked 64-bit arithmetic, the validation of every subtraction and exit 6 on overflow still apply.
  - In bullet 2, three classes of conversion are permitted: a JSON number that `JsonProtocol` declares as a `Double` (a task resource request's `Amount`) is read with Java's `Double.parseDouble` rounding; a `Long` written where the History Server's document declares a `Double` (task summaries and metric distributions) follows Java's `(double)` cast; and a `Long` that the History Server writes as SQL metric text follows Spark's `MetricUtils.stringValue`, `Utils.msDurationToString` and `Utils.bytesToString` exactly (conversion to `Float` or `Double`, Java's `%.1f` and `%.2f` formatting with `Locale.US`, and their `BigDecimal` branches). Every other lossy conversion of an input number is refused with exit 6.
  - Bullet 3 does not apply in full: its three sentences ("Each metric MUST follow the formula, source field and scope in the §11 dictionary", "Task resource totals come only from `SparkListenerTaskEnd`", "Cumulative executor or SQL updates are never added") are replaced by the derivations in `docs/shs-compatibility.md`.
  - Bullets 4, 5 and 6 (counting once per stage attempt, duration statistics, exact medians and decimal-string rounding) do not apply; bullet 7 (findings) has nothing to apply to.

**Check**: every metric in the feature maps to a section 11 row, or, for `api` and `serve`, to its derivation in `docs/shs-compatibility.md`; the section 12 vectors and V06 cases, or for `api` and `serve` the very-large-integer, negative-value and overflow cases, are listed as tests.

### IV. Visible uncertainty

- Null means missing or undefined. Zero means measured zero. They MUST never be conflated. A
  known counter absent from any measured terminal attempt makes the aggregate null and reduces
  its sample count. An attempt with no metrics object is unmeasured: it counts towards outcomes
  only and is reported in the unmeasured count (accepted change of 30 December 2026). Sample
  counts are always emitted (§6, §11).
- Incomplete, corrupt, unsupported and ambiguous inputs are classified separately (§4 FR-02,
  §10). Malformed records are never lost silently; their counts and first locations are
  reported (§3 SC-04, §6 coverage and warning objects).
- Any detected integrity defect marks the report partial, with a location and reason code. A
  complete report means no detected defect, not proof that the producer emitted every record
  (§10).
- `--strict` turns the first recoverable defect into an error without a partial payload (§5).
- Missing evidence MUST never pass an explicit check. A partial input suppresses comparison and
  returns inconclusive with exit 4 (§3 SC-04, §7).
- Comparability starts unverified and is reported with reason codes. Equal bytes never establish
  equal datasets. Stage IDs are never matched across runs in v1 (§7).
- Reason, warning and error codes come from one finite registry shared by the schema and the
  tests (§10).
- **Exception for `api` and `serve`:** their answers have no coverage, warning or partial status, so bullets 1 to 5 give way to the History Server's behaviour: missing optional fields take Spark's `JsonProtocol` defaults, unknown events are skipped, and replay stops at a missing required field. Bullet 6 (comparability) does not apply. Bullet 7 (one finite registry) applies. Every refusal still carries a registry code, a log the History Server cannot list is refused with a named cause, every reading-layer detection maps to a documented outcome, and `analyse`'s rules are unchanged.

**Check**: each new failure mode has a registry code, a status, an exit code from the section 5 table and a test; no code path turns an unknown or missing value into zero, except Spark's documented defaults in `api` and `serve`.

### V. Bounded resource use

- The reader, decoder window, per-application decoded volume, identity tables, temporary storage
  and result rows MUST each have an explicit ceiling. The provisional values are in §13. A
  ceiling is checked before insertion, and exceeding it returns `RESOURCE_LIMIT` with exit 6.
- There is no automatic fallback to unlimited memory, and no unbounded in-memory task table
  (§9 M0 item 4, §13).
- Each input is read by one sequential reader, and its events are reduced by one reducer on one
  thread, in input order. The engine behind `api` and `serve` may parse and decode lines on
  worker threads that decide nothing and hold no state beyond their batch: every state change
  stays with the one reducer, in line order, and the number of workers never changes an output
  byte (ADR 0012, accepted change of 1 January 2027). The pipeline's memory is bounded by the
  batches in flight, and its peak footprint is measured at every ceiling. Event-local
  allocations are released after each projection. Input is snapshot at open; appended data is never consumed and
  logs are never tailed (§10, §13).
- `diff` finishes and releases the first store before opening the second (§13).
- The time and space complexity of the chosen store is recorded. Constant total storage is never
  claimed (§13).
- Changing a ceiling is a recorded decision under `docs/decisions/` with measurements (§13 "to
  calibrate during M0 and M2").

**Check**: the plan lists every growing structure with its ceiling and the test that reaches it;
the tests show graceful exit 6 at each ceiling the feature introduces.

### VI. Deterministic versioned outputs

- The same input, flags and build MUST produce byte-identical JSON regardless of terminal width,
  locale or time zone. Processing duration and current time never appear in a report (§3 SC-03).
- JSON is one UTF-8 object and LF on stdout, with stable field order, no insignificant whitespace,
  exact base-10 strings for durations, bytes, identifiers and signed differences, and no NaN or
  infinity (§5, §6).
- Every document carries `schema_version` and `tool_version`. JSON Schema 2020-12 and fixtures
  are published for every command and error variant. A schema major change needs a migration note
  and a new golden suite; a minor release may add optional fields, registry codes, and values or
  ranges of an existing field that the brief already defines or implies (such as `source.family`'s
  three families and `source.segments` counting the files consumed), and republishes the schema
  beside the earlier file (§6).
- Exit codes follow the §5 table exactly. Syntax is evaluated before I/O, then baseline before
  candidate. A broken pipe is an output failure, never a successful check (§5).
- Sorting and tie-breaking rules for stages, slow tasks, findings and warnings are fixed (§5, §6).
- Text, JSON and the terminal explorer render the same frozen model (§9, §8).
- **Exception for `api` and `serve`:** their bodies are the pinned History Server's documents, byte for byte, as `docs/shs-compatibility.md` defines them. Bullet 2 (one UTF-8 object and LF, field order, whitespace, exact strings, no NaN), bullet 3 (`schema_version`, `tool_version` and published schemas) and bullet 5 (Bloodpipe's sorting and tie-breaking rules) apply to Bloodpipe's own documents only. Bullet 1 (byte-identical output regardless of terminal width, locale or time zone), bullet 4 (exit codes, syntax before I/O, broken pipe) and bullet 6 (one frozen model for every view) apply to every command.

**Check**: the feature's tests include schema validation, or for `api` and `serve` byte comparison with the History Server goldens, and stdout snapshots run under at least two locales and time zones (V08); any change to a published field states whether it is a schema major or minor change.

### VII. Native Blood builds from the pinned toolchain

- The product is a native executable written in Blood (anomalyco/blood) with the exact compiler
  pinned in `BLOOD_VERSION` (currently 0.0.26) and a locked package set (§9).
- Targets are Apple Silicon macOS and Linux x86-64. Both MUST build and pass offline tests before
  a release (§9, §18 release checklist).
- A linked native library is allowed only with a recorded version, licence notice and
  architecture decision. A JVM is allowed in the test harness only (§9).
- The implementation language MUST NOT change silently. If Blood cannot safely meet a
  requirement, the affected milestone stops and the limitation is reported (§9 M0 item 5).
- Blood code is written from the pinned toolchain's own documentation, not from memory: the
  toolchain skill and its references under `~/.blood/toolchains/v<BLOOD_VERSION>/share/skill/`,
  `blood guide` and `blood guide std`. Existing helpers are searched for with `blood pkg search`
  and `blood map` before a new one is written.
- The finish gate for any Blood change is `blood check`, `blood lint` and `blood build`, with
  `blood test` passing.

**Check**: the plan names the pinned toolchain version and every new dependency with its decision
record; the tasks end with the finish gate on both target platforms.

### VIII. Fixture-driven compatibility

- A compatibility claim (Spark version, codec, layout or vendor) MUST rest on a pinned fixture
  with expected assertions, and lapses if those tests stop being reproducible (§15, §16).
- Every public fixture records source URL, pinned commit, relative path, byte count, SHA-256,
  licence, provenance, redaction review and expected assertions in the manifest. No parser
  implementation is copied (§15).
- New Spark captures are generated in isolated, pinned containers, never on the host JVM, with
  the configuration set out in §15. Rolling captures MUST contain more than one segment.
- Vendor ordering uses explicit recognisers and approved order manifests, never modification
  time. Uncertain order is rejected with `AMBIGUOUS_ORDER` (§10).
- Availability of a fixture does not establish support. Unsupported inputs are rejected, not
  guessed (§15, §16).
- Every crash found by fuzzing keeps a minimal regression case (§15).

**Check**: every input variant in the feature's scope has a named fixture with a manifest entry
and an expected outcome; the spec lists what stays unsupported.

### IX. Independent test oracles

- Expected test outputs MUST NOT be derived from Bloodpipe itself. They come from hand-checked
  vectors (§12 and the §6 idle report) and from an independent reference reducer in the test
  harness that is not written in Blood (§15).
- A golden file is regenerated only by the oracle or by hand calculation, never by copying
  Bloodpipe's current output.
- Divergence from Spark History Server reference values either has a documented semantic reason
  or blocks the affected compatibility claim (§3 SC-02, §15 V09).
- Tests are written to fail before the feature code that satisfies them (§17 `/speckit.tasks`
  prompt).

**Check**: each expected output in the feature's tests names its oracle (vector, reference
reducer or History Server reconciliation).

### X. Reproducible performance claims

- No performance figure, speed-up, vendor certification or delivery date is claimed without
  measurement (brief preamble, §14).
- Benchmarks follow the §14 protocol: pinned reference hosts and a captured environment, fixed
  seeds and workload shapes, plain and Zstandard measured separately, one cold run and ten warm
  repetitions, median, range, peak resident memory and scratch high-water mark. Output is
  validated before any timing is accepted.
- Raw measurements and methodology are published with the claim. A budget that is missed narrows
  the claim and records the limitation before release (§3 SC-05, §18 checklist).
- History Server comparisons follow the §14 rules and never state a general speed-up from a cold
  CLI comparison. An unverified comparison is withdrawn (§14, §18).
- A monotonic clock is used only for benchmarks (§11).

**Check**: any performance statement in a spec, README or release note links to its raw
measurement and host record.

## Scope and technical constraints

- The master brief defines scope. Through M4, cluster provisioning, running user code, cloud
  credentials, log collection, SQL rewriting, cost estimates, remote storage, a History Server
  replacement, an embedded LLM, an MCP service, an editor extension and persistent processes are
  out of scope (§2), except that `bloodpipe api` answers the History Server's REST API for local
  logs and `bloodpipe serve` serves it on loopback in the foreground while the user keeps it
  running, for this purpose only (accepted change of 30 December 2026).
- M2 covers batch workloads only. No claim is made about streaming latency or throughput.
  Application end never proves workload success (§2).
- The command surface is the §5 synopsis. `analyse` and `diff` ship by M2, `check` at M3 and
  `tui` at M4. The canonical verb uses British spelling.
- The Spark model stays explicit. Provider-specific graphs and operators are stored separately and
  never presented as Spark tasks. Provider timings are never summed across overlapping systems
  (§9, §16).
- `check` is advisory until variance has been characterised through repeated runs, and it
  requires the user's explicit `--comparable` assertion, which is never inferred (§7).

## Development workflow and quality gates

- Slice 000 (M0) is a feasibility spike outside Spec Kit. Its evidence lives under `spikes/` and
  its decisions under `docs/decisions/`. Every later slice is a Spec Kit feature under
  `specs/NNN-name/`, run as specify, clarify, plan, tasks, analyse and implement (§17, §18).
- A feature spec names the brief revision it follows, keeps the brief's requirement IDs (FR, AC,
  SC, V, T) and lists its permitted exclusions (§17).
- `/speckit.plan` records any inconsistency in the brief before implementation (§17). The plan's
  Constitution Check answers every principle's **Check** line; a principle that does not apply
  says why.
- Pull requests run offline unit, golden and schema tests. Scheduled or release jobs run native
  platform, Spark integration and benchmark suites (§15).
- A slice ships only when its §18 ship gate and the relevant verification matrix rows (§15) pass.

## Governance

- **The brief is the master.** `docs/brief.md` is the specification. This constitution turns
  its rules into gates and does not override it. Where they appear to conflict, the brief wins
  and the constitution is amended to match.
- **Accepted changes come first.** Behaviour MUST NOT diverge from the brief until an accepted
  change, dated and stating what changed and why, is recorded at the top of `docs/brief.md`.
  Feature specs then cite the revision that includes it (§17).
- **Deviations need a written exception and regression tests.** Any deviation from a principle
  requires, before merge:
  1. A written exception in `docs/decisions/` naming the principle, the brief sections, the
     reason, the narrowest scope and the simpler compliant alternative that was rejected.
  2. A matching row in the plan's Complexity Tracking table that links the record.
  3. Regression tests that pin the exception's boundary, so that widening it fails a test.
  4. An accepted change in the brief, if the deviation alters product behaviour.
  An exception without all applicable parts is a constitution violation and blocks the slice.
- **Amendments bump the version.** Every amendment updates this file's version under semantic
  versioning: MAJOR for removing or redefining a principle, MINOR for adding a principle or
  section or materially expanding a rule, PATCH for wording that changes no rule. The amendment
  sets the last amended date and is committed on its own with the version in its message.
- **Compliance review.** `/speckit.plan` checks this constitution before research and again after
  design. `/speckit.analyze` treats a conflict with a MUST rule as critical. Reviewers check the
  public-repository rules in principle II on every commit.
- Runtime guidance for agents is in `AGENTS.md`. When it disagrees with the brief, the brief
  wins.

**Version**: 1.4.0 | **Ratified**: 2026-12-29 | **Last Amended**: 2027-01-01
