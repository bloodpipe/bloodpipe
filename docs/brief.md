# Bloodpipe
## Product requirements and engineering specification

**Revision 1.0 · 29 December 2026 · Proposed for implementation · Working product name**

> **Accepted change, 29 December 2026:** the working name BloodSpark became
> **Bloodpipe**, because `bloodspark` is already used by a Blood neural-network
> library. The command is `bloodpipe`. The project lives at
> `github.com/bloodpipe/bloodpipe` under the MIT licence. Nothing else in
> revision 1.0 changed. The repository moved to `github.com/haemodynamics/bloodpipe` on 31 December
> 2026 (see the accepted change below).
>
> **Accepted change, 29 December 2026:** there are no practitioner interviews or
> pilot users. Section 1's five interviews, SC-01, SC-06 and T22 are replaced
> by a utility evaluation on public data only:
>
> * **SC-01 (replaced):** on a task set built from public and generated logs,
>   each task with a ground truth recorded before any tool runs, Bloodpipe
>   answers at least as correctly as the baselines and needs fewer steps,
>   less wall time, and, for a coding agent, fewer input tokens. Baselines are
>   `jq` or `grep` over the raw log and the Spark History Server REST API.
> * **SC-06 (replaced):** the same tasks repeated on a second, independent
>   workload give the same verdict.
> * **Log availability:** a desk survey of public vendor documentation records
>   how a user obtains an event log on each platform, and where none exists.
> * **T22 (replaced):** run the utility evaluation and publish every result,
>   including the tasks where Bloodpipe does no better.
>
> **Accepted change, 29 December 2026:** a prototype utility gate (U0) runs
> before slice 001's `/speckit.implement`. A throwaway Python prototype emits
> the section 6 report for plain single-file logs, and is compared with `jq`
> and the History Server on the U1 task set. Its pass and fail criteria are
> fixed in `docs/utility-gate.md` before any run. Slice 001's specify, clarify,
> plan and tasks steps may proceed meanwhile.

> **Accepted change, 30 December 2026 (M0 close-out):** the task store is
> sorted spill runs with a k-way merge (ADR 0004), not a temporary database.
> Section 13's "temporary database" and "ordered duration index" read as
> "private spill-run files" and "sorted runs merged at EOF". The privacy,
> budget and exactness rules in section 13 apply unchanged. SQLite remains a
> recorded fallback. M0's other decisions are ADRs 0001 to 0003 under
> `docs/decisions/`.

> **Accepted changes, 30 December 2026 (owner decisions on slice 001):**
>
> * **Task ends with no `Task Metrics`:** such an attempt counts towards task
>   outcomes but is unmeasured. It does not make metric totals null. Totals and
>   sample counts cover measured attempts only, and the report shows how many
>   terminal attempts had no metrics. A metric object that is present but lacks
>   a known counter still follows section 11 (that total becomes null).
> * **ZIP input from the outset:** `analyse` (and later `diff` and `check`)
>   accept a ZIP archive such as a History Server `/logs` download or a Fabric
>   export, read in a bounded, streaming way with no extraction to disk. The
>   archive is held to the same rules as a directory: its members must form one
>   recognised application attempt, unsafe member names and nested archives are
>   refused, and ZIP-bomb ratios count against section 13's decoded ceilings.
>   Section 5's "nested archives" rejection still applies. Each slice supports
>   ZIP for the layouts it supports: slice 001 a ZIP holding one plain event
>   file; slice 002 rolling and compressed members.
> * **Untested Spark versions:** a report from a Spark version outside the
>   tested matrix carries an informational `UNTESTED_VERSION` warning. It does
>   not make the report partial and does not block `check`.

> **Accepted changes, 30 December 2026 (after the failed U0 gate, see
> `eval/results/U0.md`):**
>
> * **Speculative count:** `tasks` gains `speculative`, the number of terminal
>   attempts whose `Task Info.Speculative` is true, at application and stage
>   scope.
> * **Legacy attempt IDs:** when no record in the log carries `Stage Attempt
>   ID`, every stage and task record defaults to attempt 0 and the report
>   carries a `LEGACY_ATTEMPT_ID` warning. If any record carries it, records
>   without it are still quarantined (section 10's ambiguity rule).
> * **Settings allowlist:** the report gains `settings`, a fixed allowlist of
>   performance settings read from `SparkListenerEnvironmentUpdate`:
>   `spark.memory.fraction`, `spark.memory.storageFraction`,
>   `spark.sql.shuffle.partitions`, `spark.default.parallelism`,
>   `spark.executor.memory`, `spark.executor.cores`,
>   `spark.executor.instances`, `spark.driver.memory`, `spark.speculation`,
>   `spark.sql.adaptive.enabled` and `spark.dynamicAllocation.enabled`. A value
>   that is not a plain number, size or boolean is null. No other property is
>   read. `diff` adds `SETTINGS_CHANGED`, which sets comparability to changed.
>   Job groups, host names and every other property stay excluded.
> * **Summary output:** `analyse --summary` and `diff --summary` emit a compact
>   report of at most about 1 KB: status, coverage, runtime, job and task
>   counts, totals, the three longest stage attempts with only their non-zero
>   standout metrics, findings and warning counts. `diff --summary` also gives
>   the change in stage-covered time (the union of stage attempt intervals, never
>   a sum) and the change outside all stages, plus only the non-zero metric
>   deltas and the comparability reasons.
> * **Field selection:** `--fields PATH[,PATH]` emits only the named top-level
>   result fields, in the normal envelope.
> * **Self-describing help:** `analyse --help` and `diff --help` list every
>   JSON field with its unit, so an agent can query the report without reading
>   it whole.

> **Accepted change, 30 December 2026 (direction after the second U0 run, see
> `eval/results/U0-run2.md`):** both runs showed agents answer most cheaply
> through the Spark History Server REST API, which they already know. Bloodpipe
> therefore answers that API itself, with no Java and no long-lived service:
>
> * **`bloodpipe api PATH ENDPOINT`:** answers a Spark History Server
>   `/api/v1` read endpoint for the log at `PATH`, with the same JSON the
>   pinned History Server (Spark 4.1.4) returns for that log. The supported
>   endpoint list and every documented difference live in
>   `docs/shs-compatibility.md`.
> * **`bloodpipe serve PATH... [--port N]`:** an optional foreground server
>   that answers the same endpoints over HTTP, bound to loopback only, default
>   port 18080, read-only, so existing History Server clients work unchanged.
>   It runs only while the user keeps it running. This lifts "live History
>   Server replacement" and "persistent background processes" from section 2's
>   out-of-scope list for this purpose only; the UI pages are out of scope.
> * **Privacy:** the API mode returns what the History Server returns for the
>   same log, which includes fields section 13 excludes from Bloodpipe's own
>   reports (application names, hosts, properties, SQL descriptions). This is
>   permitted only in `api` and `serve`, which the user invokes on their own
>   machine; `analyse`, `diff` and `check` keep section 13's rules.
> * **Bloodpipe's own commands stay:** `analyse`, `diff` and `check` remain,
>   with findings, comparison and CI exit codes the History Server lacks.
> * **Evidence:** a differential harness compares Bloodpipe with the pinned
>   History Server on every log it can load. Accuracy and agent cost are judged
>   by a new gate, `docs/utility-gate-2.md`, fixed before any run. The first
>   gate's results stay published.

> **Accepted changes, 30 December 2026 (owner decisions on the tool survey,
> `docs/research/existing-tools.md`):** capabilities are reimplemented from
> other tools' documented behaviour, never from their code.
>
> * **Within existing slices:** exact projection of every task counter,
>   including nanosecond ones (slice 001); Databricks rollover ordering by
>   `Rollover Number` and codec detection by signature (slice 002); busy and
>   idle wall time from an exact union of task intervals, separate task-time
>   ratios that are never stacked to 100%, richer evidence for the three
>   findings, and a `SHUFFLE_READ_TAIL` finding at Spark's documented adaptive
>   execution thresholds (slice 003).
> * **Metric limits in `check` (slice 005):** explicit, opt-in limits on spill,
>   failed attempts and stage time, each with no default, alongside the runtime
>   limit. Section 7's runtime-only rule is lifted for these.
> * **Slice 007, capacity:** exact core-time from executor add and remove
>   events, the idle core share, peak concurrent cores, tasks per core and a
>   tiny-task observation. Executor IDs and hosts are never printed in
>   Bloodpipe's own reports.
> * **Slice 008, SQL metrics:** numeric SQL operator metrics only (rows, file
>   and broadcast sizes), sharing the `api` SQL replay. No query or plan text in
>   Bloodpipe's own reports.
> * **Slice 009, stage matching in `diff`:** section 7's "no matching in v1"
>   rule is lifted for this slice only. Matching uses plan hashes keyed with a
>   per-run random key so no plan text leaks, and every match shows its
>   evidence and confidence; unmatched stages are listed. Unmatched or
>   low-confidence stages never produce a stage delta.
> * **Slice 010, performance models:** a critical-path and ideal-parallelism
>   estimate in a separate `model` object, always labelled as a model, never as
>   a measurement or a saving. It ships only after its own validation gate,
>   fixed before any run, compares its estimates with measured reruns.
> * **Rejected:** executor-count simulations, severity grades, cost accounting,
>   root-cause labels, skewness coefficients, LLM advice, and failing a build on
>   any finding without an explicit `check` limit.

> **Accepted changes, 30 December 2026 (SP1, ADR 0005):** `serve` runs on a
> hand-written HTTP/1.1 layer over `std`. It takes an optional, repeatable
> `--bind ADDR` limited to loopback addresses (default `127.0.0.1` and `::1`);
> any other address is refused before a socket exists. SIGTERM exits 143
> (128 + 15) and SIGINT exits 130, both after closing listeners and finishing
> in-flight responses within a drain deadline; section 5's table gains 143.

> **Accepted change, 30 December 2026 (owner decisions on `api`):** slice 001 is
> split into 001a (`analyse` and shared reading), 001b (`api`, every endpoint
> including SQL) and 001c (`serve`). `bloodpipe api PATH ENDPOINT` prints the
> History Server's body on stdout and exits 0 for 2xx, 2 for 400 and 404, and 3
> for 500 and 503; for Jersey's own 404 it prints an empty body and a fixed note
> on stderr; on a terminal it refuses a body holding terminal controls, or a
> ZIP, with `UNSAFE_TERMINAL_OUTPUT`, exit 2. Section 5's synopsis gains
> `bloodpipe api PATH ENDPOINT` and
> `bloodpipe serve [--port N] [--bind ADDR]... PATH...`.

> **Accepted change, 30 December 2026 (ADR 0007):** `serve` limits each client
> rather than exiting: at most 128 connections (accepting pauses at the
> limit), 16 large answers at once (a further one waits up to 30 seconds, then
> its connection closes unanswered), an 8 KiB request head, a 256 KiB send
> queue per connection and an 8-second idle timeout. Reaching one acts on that
> connection only and never exits 6. Section 13's ceilings still end `serve`
> with exit 6 when its inputs reach them at startup.

> **Accepted change, 30 December 2026 (ADR 0008):** section 11's 'Use a
> monotonic clock only for benchmarks' governs measurement and output. `serve`
> may read the monotonic clock for its idle timeout, drain deadline, lingering
> close, accept back-off and large-answer wait, and the wall clock for the
> HTTP `Date` header; no report or answer body depends on a clock.

> **Accepted changes, 31 December 2026 (slice 003, owner decisions on its
> escalations, `specs/003-findings-and-diff/`):**
>
> * **`SETTINGS_CHANGED`:** raised only when both runs carry a value for a
>   setting and the values differ in meaning: sizes compare in bytes (`4g`
>   equals `4096m`), booleans ignore case, numbers compare exactly. A setting
>   null on either side never raises it. The delta shows both values as
>   written.
> * **`UNTIMED_INTERVALS`:** a new delta reason marking a wall-time delta that
>   is inexact because some stage or task intervals lacked times. It joins
>   section 7's reasons.
> * **`PARTIAL_INPUT`:** a delta reason only, never in `reasons`.
> * **`diff --summary`:** each side holds status, the longest stage attempts
>   with their finding codes, finding counts and warning counts, plus the
>   stage-covered and outside-stage times, the non-zero deltas and the
>   comparability reasons. Hard limit 6,144 bytes; median target 1,152.
> * **Section 5 and 6 updates:** `diff` takes `--summary` and `--fields`; a
>   `diff` error names the failing `side`; the analyse and diff schemas move to
>   a new minor version shared with slice 002 (whichever lands second takes
>   the next minor).
> * **Section 11 updates:** `SHUFFLE_READ_TAIL` (at least 10 winning attempts,
>   largest read strictly over 5 times the median and over 268,435,456 bytes,
>   Spark's adaptive execution defaults), p95 by nearest rank, and the evidence
>   keys in `specs/003-findings-and-diff/contracts/registry.md`.
> * **Out of scope for slice 003:** a speculative-winner count and average
>   active tasks.
>
> **Clarification, 31 December 2026 (slice 002):** a rolling set without
> segment 1 is partial (`MISSING_SEGMENT`), not refused, reading section 10's
> "require index 1" with AC-03. `api` and `serve` refuse gzip and Databricks
> rollover inputs, which the pinned History Server cannot list. The `emr`
> family needs the `-amzn-` version tag.

> **Accepted change, 31 December 2026 (owner decision):** the repository moved
> from the `bloodpipe` organisation to `haemodynamics`, as
> `github.com/haemodynamics/bloodpipe`; the project and command stay
> `bloodpipe`. GitHub redirects the old URLs, and the empty `bloodpipe`
> organisation is kept so nobody can claim the name; no repository named
> `bloodpipe` may ever be created in it, because that would end the redirects.
> Published schema `$id` values keep the `github.com/bloodpipe/bloodpipe` form
> as stable identifiers; new schemas use the new address.

> **Accepted change, 31 December 2026 (owner decision on release channels,
> section 19):** Bloodpipe is distributed through GitHub Releases (macOS arm64
> and Linux x86-64 binaries built by CI on each version tag, with SHA-256
> checksums and build provenance attestations), a one-line install script that
> picks the right binary and verifies its checksum, and a Homebrew tap,
> `haemodynamics/tap`, updated by CI on each release. Linux packages are not
> planned.

> **Accepted change, 31 December 2026 (owner decision on the History Server
> comparison, sections 14 and utility gate 2):**
>
> * **Run last, on an idle machine:** the published comparison with the History
>   Server runs at the very end of slice 004, when no agent, build, test or
>   container is running. Each repetition records the load average first and
>   is rejected if the one-minute load is above 1.0. Measurements taken while
>   other work ran are not published.
> * **Same machine, History Server run natively:** the History Server runs on
>   the same host as Bloodpipe, from the pinned Apache Spark 4.1.4 binary
>   distribution on a pinned JDK 21, with its configuration recorded, reading
>   the same files from the same disk. It does not run in a container, because
>   on macOS a container adds a virtual machine that would penalise the History
>   Server. Results are stated as "on this machine, the History Server took X
>   and Bloodpipe took Y", with the host described.
> * The container baseline in `bench/results/shs-baseline.md` stays as a
>   recorded earlier measurement and is superseded by the native run.

> **Accepted changes, 31 December 2026 (owner decisions on slice 004,
> `specs/004-captures-scale-evaluation/`):**
>
> * **Section 14 method:** the native, idle-machine History Server comparison
>   above is the publication method. macOS arm64 on this host is the primary
>   reference; Linux x86-64 is secondary and comes from GitHub-hosted
>   `ubuntu-24.04` runners, measured on three separate days with the spread
>   published, Zstandard only at 5M and 10M because of runner disk. These
>   runners do not count as pinned hardware, and Linux figures are labelled so.
> * **Full protocol everywhere:** one first run and ten warm repetitions for
>   every case including 5M and 10M, about 30 to 40 idle hours split over
>   several sittings.
> * **Utility evaluation (T22):** the U1 tasks rerun with the real binary,
>   10 runs per task and arm (about 570 agent sessions), so SC-01 and SC-06 are
>   decided. The `api` arm's helper is backed by `bloodpipe serve`, so slice
>   001c merges before slice 004 closes. The History Server arm runs natively,
>   not in a container.

> **Accepted changes, 31 December 2026, later (owner decisions on the scope of
> the published comparison; these supersede "Full protocol everywhere" above):**
>
> * **Sizes:** the published performance comparison, and section 14's published
>   timings for both tools, cover cases up to 1M task attempts only (`n100k`,
>   `n1m` and `hot1m`, every variant), on macOS and on the Linux runners. The
>   5M and 10M cases are not timed or published for either tool. Section 14's
>   5M stress row is withdrawn from publication.
> * **Ceilings still tested, untimed:** the 10M ceiling and the 4 GiB scratch
>   limit remain requirements. They are verified by tests and by the engineering
>   measurements in ADR 0009 (scratch bytes and peak memory), and `hot10m-over`
>   must still end with `RESOURCE_LIMIT`. None of these is quoted as a
>   performance figure.
> * **Repetitions, a stopping rule fixed in advance:** each cell has one first
>   run, then at least 5 and at most 10 warm repetitions. Warm repetitions stop
>   early only under a rule committed before the final session starts: from the
>   fifth warm repetition, a cell stops when every verdict it feeds is settled
>   at 95% confidence (a bootstrap interval wholly on one side of the
>   threshold; for a memory limit, a peak already over it or at most 90% of
>   it). This is a stated 95% rule, not a proof that more repetitions could not
>   change the verdict. A cell whose verdicts never settle, and any cell whose
>   median is published without a verdict, runs all 10. Comparison cells
>   alternate the two tools' repetitions and stop as a pair.
> * **Community results:** after the first release, a separate page invites
>   results from other machines, validated by `bench/report.py --check` and never
>   mixed into the headline comparison. The call is drafted for the owner's
>   approval before anything is posted.

> **Accepted change, 31 December 2026, later still (owner decision on `api`
> memory, recorded before the measurements it governs):**
>
> * **`api` memory budget:** at any one ceiling of section 13 or ADR 0009, at
>   its real value, `bloodpipe api`'s peak memory footprint is at most
>   1.5 GiB on the macOS reference host. The figure is the process's physical
>   footprint, which counts compressed memory, not resident set size alone.
> * A ceiling that breaks the budget is fixed or lowered; the budget is never
>   raised to fit a measurement. The check is untimed and is not a published
>   performance figure.

> **Accepted changes, 31 December 2026 (owner decisions on the development
> handoff "Bloodpipe development updates": slices 011 to 013):**
>
> * **Slice 011, work per unit of input:** a versioned `efficiency` section in
>   full `analyse` and `diff` reports, reusing slice 003's totals, attempt
>   selection and coverage rules, with absolute metrics kept alongside. Fields:
>   `wall_ms_per_input_gb`, `executor_run_ms_per_input_gb`,
>   `executor_cpu_ms_per_input_gb` (from the task CPU counter, never run time),
>   and shuffle read, shuffle write and disk spill bytes per input byte. Decimal
>   GB; exact numerator and denominator held internally with checked
>   arithmetic; null with a reason for a missing, incomplete or zero
>   denominator; a zero baseline ratio shows the absolute delta without a
>   percentage. Input counters are observed reads, never "dataset size". Every
>   comparability warning, including `INPUT_BYTES_CHANGED`, is kept, and a ratio
>   never overrides an inconclusive verdict. Core-hours per TB is not added
>   without a separate owner decision, because it sits next to the rejected
>   cost accounting; per-record and output ratios wait for verified counters.
>   Depends on slice 003; built after slice 004.
> * **Slice 012, physical plan changes in `diff`:** a versioned `plan_changes`
>   section comparing final executed plans (join strategy, shuffle and
>   broadcast exchange counts, reused exchanges distinguished, unknown operators
>   kept as unknown), with coverage, plan phase per side, match confidence,
>   evidence codes and unmatched counts. A substitution is reported only for a
>   unique, high-confidence correspondence supported by independent evidence;
>   ambiguity never yields a pairing, within-run AQE changes stay separate from
>   cross-run changes, and no change is presented as a cause. Bloodpipe's own
>   output never contains keys, hashes, SQL, plan fragments, predicates, table
>   or column names, or unrecognised node labels. It starts with a feasibility
>   gate whose criteria are fixed before any capture runs: reliable finality
>   evidence on both Spark 3.5.10 and 4.1.4, and a forced join-strategy change
>   detected correctly in both directions. If the gate fails, the slice is
>   narrowed or dropped. Depends on slices 008 and 009.
> * **Slice 013, more `check` policies:** explicit, opt-in limits with no
>   defaults on shuffle read and write bytes, executor CPU, the application-wide
>   p95 of eligible winning task durations (rank ceil(0.95 × N) over the pooled
>   population, never averaged stage percentiles), and the two slice 011 ratios
>   (shuffle read per input byte, CPU per input GB). Strict greater-than; a
>   zero baseline is inconclusive; flag spelling follows slice 005. Global
>   eligibility applies first. Under an explicit opt-in flag (for example
>   `--allow-input-change`), the normalised policies alone are evaluated across
>   changed input while absolute policies stay inconclusive; without it, a
>   detected input change keeps every policy inconclusive. Policy aggregation
>   is defined by slice 005 and inherited, not redefined. Exit codes 0, 4 and 5
>   are unchanged, and a plan change alone never fails a build. Depends on
>   slices 005 and 011.
> * **Evaluation:** each of these slices adds a small known-answer set
>   (strategy change, changed input volume, CI verdicts), scripted where
>   possible, not a rerun of the full agent evaluation. Their resource figures
>   are internal engineering measurements, not published performance figures.
> * **Not planned:** the proposed practitioner study. Usefulness is tested only
>   with public or generated data.
> * Release milestones are unchanged; none of these slices is specified before
>   slice 004 finishes.

> **Accepted change, 1 January 2027 (owner decision on the first release):**
>
> * The first release, 0.1.1, ships before slice 004's benchmark, once slice
>   001c (`serve`) and `api`'s single-threaded speed-up have merged. It
>   publishes no performance figures: the README says they follow from the
>   idle-machine session, and states only what does not depend on load
>   (answers identical to the History Server's recorded answers, refusals,
>   ceilings and budgets). Known limitations are stated, including `api`'s
>   first-answer time on large logs and the memory cost of high-level
>   Zstandard.
> * The multi-threaded replay pipeline, slice 004's remaining tasks, the
>   utility evaluation and the History Server comparison follow in the next
>   release, where the published figures first appear. This replaces "first
>   release after slice 004's benchmark".

> **Accepted changes, 1 January 2027 (owner decisions on memory):**
>
> * **High-window Zstandard:** section 14's memory budgets gain an allowance,
>   for a log whose Zstandard frames declare a window above 8 MiB, equal to
>   the decoder's bound for that window (2 × window + 128 KiB, at most
>   128.1 MiB at the 64 MiB ceiling). The allowance is read from the frame
>   header before allocation, applies only to such logs, and is stated in the
>   README. Logs are still read, not refused. ADR 0003's 64 MiB window ceiling
>   is unchanged.
> * **`serve` memory:** `serve` is held to the same 1.5 GiB peak-footprint
>   budget as `api`, at any one ceiling at its real value on the macOS
>   reference host. A new catalogue-wide ceiling of 1,000,000 loaded files
>   (about 0.3 GiB) is added; beyond it, loading ends with `RESOURCE_LIMIT`
>   and exit 6. ADR 0011's unbounded worst case no longer applies.

> **Accepted change, 1 January 2027 (owner decision on early figures):**
>
> * Release 0.1.1's README may publish one early side-by-side comparison,
>   measured on 1 January 2027 on the macOS reference host while other work
>   ran, overriding for this release only the rule that published figures
>   come from an idle session. It is labelled "preliminary, measured on a busy
>   machine", states the load recorded for each repetition, the build and its
>   commit, the cases, the repetitions and the host, and is phrased "on this
>   machine, the History Server took X and Bloodpipe took Y". It makes no
>   general speed claim and no gate verdict. The idle-session figures in the
>   next release replace it.

> **Accepted change, 1 January 2027 (owner decision on the replay pipeline):**
>
> * The multi-threaded replay pipeline (ADR 0012, accepted) becomes its own
>   slice, S014, built after slice 004 and before slice 008, so the SQL and
>   plan-change work is written into its structure. Slice 004 freezes and
>   measures the current single-threaded build, and gate 2's criterion 6 is
>   reported on that build as measured, passed or not; it is re-measured after
>   S014 merges.

> **Accepted change, 1 January 2027 (owner decision on features before measurement):**
>
> * Feature work starts now rather than after slice 004. Slices 005, 011,
>   S014, 006 and 007 are active; 008 still waits for S014.
> * Slice 004's agent evaluation (T045, T046) and final idle session (T058 to
>   T061), with slice 002's T073, move to after S014 merges. They freeze and
>   measure the release that includes S014, not 0.1.1, so gate 2's criterion 6
>   is reported once, on the pipeline build. Until then the README keeps its
>   preliminary comparison.
> * Slice 004 finishes its other open tasks (the rehearsal, T050, T051, T056,
>   T057 and PR #13) now, then waits for S014.

> **Accepted change, 2 January 2027 (owner decision on the TUI's look):**
>
> * `tui` uses colour, replacing slice 006's "no colour" choice (TUI-13). The
>   palette is the brand palette in `docs/brand/`, in true colour or 256
>   colours, falling back to the 16 ANSI colours, and to none under `NO_COLOR`
>   or `--no-color`. Colour marks status (succeeded, failed, partial or
>   warnings), finding codes and their key figures, a per-view accent on the
>   header bar and key hints, and dimmed secondary text (units, sample counts,
>   zeros). Colour never carries meaning alone: every status keeps its text or
>   code. Only Bloodpipe's own labels are styled; text from a log stays
>   sanitised and never selects its own style.
> * A block-letter Bloodpipe logo appears on the loading screen and the help
>   screen, with a one-line wordmark in the header bar. Loading moves inside
>   the full-screen view, so nothing is left in the terminal after exit.
> * This lands in slice 006's pull request (#17), before it merges.

> **Accepted change, 2 January 2027 (owner decision on the tagline):**
>
> * Bloodpipe's tagline is "Debug Spark jobs without standing up a History
>   Server." It replaces "Where your Spark run spent its time." in the banner,
>   the social preview, the brand notes, the README's banner alt text and the
>   `tui` loading and help screens. The Homebrew description becomes "Debug
>   Spark jobs from their event logs, without a History Server". Descriptions
>   of `analyse` itself keep "where a run spent its time".
> * The `tui` logo is the banner wordmark: heavy lowercase `bloodpipe` with
>   the blood drop as the dot of the i, and a one-line wordmark fallback in
>   Chinese, Japanese and Korean locales.

> **Accepted change, 2 January 2027 (owner decision on positioning and product priorities):**
>
> * The README leads with "Your Spark job took 20 minutes yesterday. Today it
>   took an hour. Find out what changed." and positions Bloodpipe as the
>   `git diff` of Spark performance. `analyse` and `diff` come before History
>   Server compatibility; Blood is mentioned only in the build-from-source
>   instructions. Copy states only measured, reproducible benefits, with no
>   superlatives. The banner tagline is unchanged.
> * Product priorities, ahead of further terminal work: release `check`; a
>   reusable GitHub Action; a `spark-performance` skill for AI coding agents;
>   a `bloodpipe demo` command with bundled example logs; reproducible example
>   workloads and datasets; a terminal recording of a real regression;
>   reproducible comparative benchmarks against the Spark History Server and
>   other relevant tools.

**Decision** Build a native, offline CLI in Blood that tells a data engineer where a Spark run spent time and what changed between two runs. Give coding agents the same evidence in stable JSON. Ship an interactive terminal view once the command contracts are reliable.

**First proof** Take two event logs from the same pipeline, identify a slower stage and show whether the increase coincides with more shuffle, spill, retries or uneven task durations. An engineer must be able to check the conclusion against the underlying counters. If the evidence is inadequate, say which measurement is missing.

This is the canonical design input for a sequence of GitHub Spec Kit features. Requirements and proposed targets below describe future work. No Blood performance figures, vendor certifications or delivery dates are claimed.

| Part | Use |
|---|---|
| A · Product | Scope, users, success criteria, user stories and acceptance tests |
| B · Contracts | CLI, output, errors, comparisons and terminal interaction |
| C · Engineering | Input formats, replay, metrics, resource limits and portability |
| D · Verification | Fixtures, test oracles, benchmarks and release decisions |
| E · Delivery | Spec Kit prompts, phased tasks, traceability and references |

# A · Product

## 1. Problem and audience

A developer receives a Spark event log after a slow batch run. The cluster may have gone away. The developer may lack access to the original workspace, or need to compare it with a local experiment. Reading raw listener records is laborious. A coding agent needs bounded, structured evidence before it can judge a proposed optimisation.

| User | Question | Useful result |
|---|---|---|
| Data engineer on call | Which completed stage attempt should I inspect first? | Ranked durations, outcomes and evidence for unusual tasks |
| Pipeline author | Did the change reduce work or merely move it? | Wall time and resource deltas, with comparable input caveats |
| CI maintainer | Should a regression block this change? | Explicit policy, exact exit semantics and evidence of missing data |
| OpenCode user | Can I verify a performance claim without pasting logs into a model? | Small, sanitised summaries accessible through ordinary shell tools |

The initial adoption hypothesis is that engineers who already have logs will prefer a local command when access, JVM setup or repeated comparisons are cumbersome. Log availability is a product risk. Interview five practitioners before committing to hosted integrations. Ask them to demonstrate how they obtain an export, without collecting their data.

## 2. Boundaries and milestones

| Milestone | Required outcome | Hold back |
|---|---|---|
| M0 · Feasibility | Pinned Blood build, bounded reader, exact counters and Zstandard proof on target hardware | Public compatibility claims |
| M1 · Developer preview | One plain event file, text and JSON summary, stage evidence, safe partial results | Broad vendor support |
| M2 · Public CLI MVP | M1 plus Spark rolling and Zstandard inputs, validated Databricks Classic and EMR samples, diagnostics and two-run comparison | Automated performance gates |
| M3 · Automation | Explicit regression policy, agent recipes and CI examples | Automatic baseline selection |
| M4 · Terminal explorer | Keyboard-driven drill-down on the same reports | Live polling and remote access |
| Later · Separate decisions | Databricks query profiles, Snowflake exports and execution graphs | Cross-engine task equivalence |

M2 covers batch workloads. Streaming records may coexist, but the product makes no claim about micro-batch latency or throughput. A completed application can contain failed jobs. Application end alone never proves workload success.

Out of scope through M4 are cluster provisioning, running user code, cloud credentials, log collection, SQL rewriting, cost estimates, remote storage clients, live History Server replacement, an embedded LLM, MCP service, VS Code extension and persistent background processes. An editor or agent can invoke the CLI.

## 3. Product acceptance

- **SC-01** At least four of five pilot engineers with an available supported log identify the longest completed stage attempt and one supporting metric within two minutes using only the quickstart. Record failures separately for obtaining a log.
- **SC-02** All exact counts and sums agree with hand-calculated golden tests. Every divergence from Spark UI reference values has a documented semantic reason or blocks the affected compatibility claim.
- **SC-03** The same input, flags and build produce byte-identical JSON, regardless of terminal width, locale or time zone. Processing duration and current time stay out of reports.
- **SC-04** A run with missing evidence never passes an explicit check on that evidence. No silent loss of malformed records.
- **SC-05** Meet the provisional resource budgets in section 14 or narrow performance claims and record the measured limitation before release.
- **SC-06** For the product validation decision, at least three pilot users independently repeat the comparison on a second workload within two weeks. Gather this by consent in follow-up interviews. Ship no usage tracking.

## 4. Independently testable stories

### US1 · P1 · Inspect a run

**FR-01** Accept one supported local application attempt. Report source family, Spark version when present, coverage, wall time, observed job outcomes, stage attempts, task-attempt outcomes and resource totals. Show the five longest timed stage attempts by default. Label failed attempts visibly.

**AC-01** Given the worked example in section 12, when I run `bloodpipe analyse run.json`, I see 12 seconds of application time, eight successful attempts and 800 bytes of shuffle read. The corresponding JSON preserves exact units.

**AC-02** Given two overlapping jobs that reference one stage attempt, the application counts its task metrics once. Both jobs may link to the stage ID. The UI never sums stage durations as application time.

### US2 · P1 · Trust an imperfect export

**FR-02** Classify incomplete, corrupt, unsupported and ambiguous inputs separately. **FR-03** Read supported rolled segments in numeric order and preserve provenance without exposing paths in JSON.

**AC-03** Given a missing intermediate segment or a truncated last event after valid records, return a partial report with a location and reason. Given two application identities, refuse to combine them. An unknown extension event alongside a complete standard run is informational.

**AC-04** The same logical events in plain text, Zstandard and contiguous rolled segments yield matching metric and outcome subtrees. Source metadata may differ.

### US3 · P1 · Diagnose a costly stage

**FR-04** Rank timed attempts and attach quantified findings. **FR-05** Distinguish workload resource consumption from successful task duration distributions.

**AC-05** Given one slow task among eight in section 12, identify its stage attempt, duration ratio and sample size. Given only seven tasks, suppress the ratio finding. A killed speculative attempt must affect observed resource use when measured, without entering the successful duration sample.

### US4 · P1 · Compare two runs

**FR-06** Show directional deltas for supported application metrics. Preserve both underlying values. **FR-07** Expose uncertainty when input size, execution environment or stage identity differs.

**AC-06** For baseline 12,000 ms and candidate 15,000 ms, show +3,000 ms and +25%. A zero baseline yields a null percentage. Different stage IDs never imply correspondence. An incomplete report suppresses comparison by default.

### US5 · P2 · Use the CLI in an agent or CI job

**FR-08** Provide deterministic versioned JSON and stable exit codes. **FR-09** Require explicit thresholds and an assertion of comparable workloads before failing a build for performance.

**AC-07** A 25% increase breaches a 10% limit. Equality with the limit passes. Missing data, a failed job or an unconfirmed comparison produces an inconclusive check. A plain diff with a slower candidate still succeeds if both reports are complete.

### US6 · P3 · Explore locally

**FR-10** Provide a read-only terminal explorer with keyboard navigation, visible units and a persistent coverage indicator.

**AC-08** An engineer can move from overview to a stage attempt and its slowest retained tasks, return with the selection preserved, and exit with terminal state restored after normal exit or interruption.

# B · Public contracts

## 5. CLI

```text
bloodpipe --version
bloodpipe analyse PATH [--json] [--top N] [--strict]
bloodpipe diff BASELINE CANDIDATE [--json] [--strict]
bloodpipe check BASELINE CANDIDATE --comparable --max-runtime-increase-pct N [--json]
bloodpipe tui PATH
bloodpipe api PATH ENDPOINT
bloodpipe serve [--port N] [--bind ADDR]... PATH...
```

`analyse` and `diff` ship by M2. `check` ships at M3 and `tui` at M4. Provide `--help` at root and per command. Use British spelling for the canonical verb. Support `--` before positional paths. No glob expansion by the program. Read one regular file or a recognised application directory per path. Reject URLs, stdin, devices, nested archives and ambiguous directories in v1.

`--top` is an integer from 1 to 100, default 5. It limits returned stage rows, never totals. Rank by duration descending, then stage ID and attempt ascending. Untimed rows follow timed rows. Emit total and omitted counts. `--strict` stops at the first recoverable integrity defect and returns an error without a partial payload. It does not reject unknown extension events.

Text mode presents coverage first, then wall time and outcomes, resource metrics, stage rows, findings and warnings. Use IEC units with two decimals for scaled values and raw bytes below 1 KiB. Show missing as `n/a`. Disable colour when redirected or `NO_COLOR` is set. JSON mode emits one UTF-8 object and LF to stdout, with no progress text. Buffer the bounded report until validation ends. Errors in JSON mode use the same envelope once JSON mode is recognised. No raw parser exception strings.

| Exit | Meaning | Caller action |
|---|---|---|
| 0 | Complete analysis or diff, or check passed | Read outcome fields separately |
| 1 | Unexpected internal failure | Report sanitised build and error code |
| 2 | Invalid syntax, flags or threshold | Fix command |
| 3 | Input unavailable, unsupported, ambiguous, strict rejection or no useful records | Obtain a supported export |
| 4 | Partial analysis or inconclusive diff/check | Inspect coverage and missing evidence |
| 5 | Confirmed policy breach, check only | Review regression |
| 6 | Resource ceiling reached | Reduce input or change documented build limits |
| 130 | User interrupt | Discard incomplete output |
| 143 | Terminated by SIGTERM (`serve`) | Discard incomplete output |

Evaluate syntax before I/O, then baseline before candidate. A fatal read or resource failure takes precedence over a previously observed partial condition. A user interrupt or broken output stream may prevent a complete JSON document. Consumers must check process status and parse the whole document. Treat broken pipe as output failure, never a successful check.

## 6. JSON v1

The following is a complete minimal synthetic report for an idle application with start and end records only. It includes the fields added by the accepted changes of 30 December 2026 (`settings`, `tasks.speculative` and `unmeasured_attempts`). Use this as a contract test, independent of the eight-task example.

```json
{
  "schema_version": "1.0",
  "tool_version": "0.1.1",
  "command": "analyse",
  "status": "complete",
  "result": {
    "source": {"family":"spark","spark_version":null,"segments":1,"compacted":false},
    "settings": {
      "spark.memory.fraction":null,"spark.memory.storageFraction":null,
      "spark.sql.shuffle.partitions":null,"spark.default.parallelism":null,
      "spark.executor.memory":null,"spark.executor.cores":null,
      "spark.executor.instances":null,"spark.driver.memory":null,
      "spark.speculation":null,"spark.sql.adaptive.enabled":null,
      "spark.dynamicAllocation.enabled":null
    },
    "coverage": {"records":2,"ignored":0,"invalid":0,"unknown":0},
    "runtime_ms": "1000",
    "jobs": {"succeeded":0,"failed":0,"unresolved":0},
    "tasks": {"success":0,"failed":0,"killed":0,"other":0,"speculative":0},
    "metrics": {
      "executor_run_ms":null,"jvm_gc_ms":null,"input_bytes":null,
      "shuffle_read_bytes":null,"shuffle_write_bytes":null,
      "disk_spill_bytes":null,"memory_spill_bytes":null,"max_task_peak_execution_bytes":null
    },
    "samples": {
      "executor_run_ms":0,"jvm_gc_ms":0,"input_bytes":0,
      "shuffle_read_bytes":0,"shuffle_write_bytes":0,
      "disk_spill_bytes":0,"memory_spill_bytes":0,"max_task_peak_execution_bytes":0
    },
    "unmeasured_attempts":0,
    "stage_count":0,"stages_omitted":0,"stages":[],
    "findings_omitted":0,"findings":[]
  },
  "warnings":[],
  "warnings_omitted":0,
  "error":null
}
```

**Type rules** All envelope keys are required. Status is `complete`, `partial`, `inconclusive`, `breach` or `error`. Errors have null result and an error object with stable `code` and safe `message`. Otherwise error is null. Use exact base-10 strings for durations, byte values, identifiers and signed differences. Counts are bounded JSON integers. Ratios and percentages are decimal strings rounded half away from zero to two places. No NaN or infinity. Null means missing or undefined. Zero means measured zero. Use stable field order, UTF-8 and no insignificant whitespace in actual output. The example is pretty-printed.

| Object | Required fields and semantics |
|---|---|
| source | family = spark, databricks_classic or emr only with positive format evidence, otherwise spark for standard records. spark_version is a validated numeric version with optional safe suffix or null. segments counts files consumed |
| coverage | records counts nonblank physical records including invalid lines. ignored counts recognised unused events. unknown counts unrecognised event types. invalid counts malformed or structurally rejected records. Categories are disjoint |
| stage | stage_id, attempt_id, outcome (succeeded, failed, unresolved), duration_ms, tasks, metrics, samples, duration_samples, median_ms, max_ms, slowest_tasks. Reuse report task and metric shapes |
| slow task | task_id, index, attempt, duration_ms, speculative. Retain up to five successful timed attempts per stage, descending duration then ascending numeric task ID. Missing optional attributes are null |
| finding | code, stage_id, attempt_id, evidence (rule-specific values in section 11). Sort by numeric stage and attempt then code. Cap at 50 globally, including findings for rows outside top N |
| warning | code, side (input, baseline or candidate), segment (one-based ordinal or null), line (one-based within segment or null), count. Group by side and code, retain first location, sort by side then code, show first 50 groups |
| diff | result contains baseline and candidate analysis results with five rows each, comparability (unverified or changed), reasons (sorted unique codes), deltas keyed by runtime_ms and all metric keys. Each delta has before, after, absolute, percent, reason. `settings_changes` lists each setting that raised `SETTINGS_CHANGED` with both values as written. No raw paths |
| check | Same as diff plus policy containing max_runtime_increase_pct, comparable and verdict (pass, breach or inconclusive). Policy is runtime-only in v1 |

Omitted fields ending in `_omitted` count excluded rows or groups. Publish JSON Schema 2020-12 and fixtures for every command and error variant. Schema major changes require a migration note and new golden suite. Minor releases may add optional fields. Consumers ignore unknown fields, reject unknown major versions and treat unknown status values as inconclusive.

## 7. Comparison and automation

For every delta, compute candidate minus baseline. With a positive baseline, percent equals 100 times the difference divided by baseline. Zero baseline retains the absolute difference and sets reason `ZERO_BASELINE`. A defined difference with no caveat has null reason. If either operand is unavailable, emit available operands and null differences with `MISSING_METRIC`. A wall-time delta that is inexact because some intervals lacked times carries `UNTIMED_INTERVALS`. If either analysis is partial, suppress all differences with `PARTIAL_INPUT` and return inconclusive, exit 4. A complete diff can contain individual unavailable deltas.

Stage IDs are local to a run. Show independent rankings side by side. Do not match by name, ID, DAG position or duration in v1. A future mapping feature must expose its mapping and confidence. The execution plan can change with adaptive query execution.

Comparability starts unverified. Emit `WORKLOAD_UNVERIFIED` on ordinary diffs. Add `INPUT_BYTES_CHANGED` when both measured input totals exist and differ, `VERSION_CHANGED` for different known Spark versions and `SOURCE_CHANGED` for different known families. Any of these three sets comparability to changed. Emit `INPUT_UNKNOWN` or `VERSION_UNKNOWN` when either corresponding operand is missing. Equal bytes cannot establish equal datasets. Cluster size, caching, contention, query semantics and output correctness remain external checks.

For `check` accept a decimal limit from 0 to 10000 inclusive with at most two fractional digits. Missing `--comparable` on an otherwise valid check returns inconclusive, exit 4. The flag asserts equivalent workload, data, environment, warm-up and correctness checks. It may cover unknown metadata but cannot override detected changes. Require both reports complete, positive baseline time, candidate time available, at least one successful job per run, no failed or unresolved jobs, and no unresolved stages. Failed attempts subsequently retried may remain in evidence. Suppress the verdict on unmet conditions and include all applicable reason codes. Compare strictly greater using checked integer arithmetic in hundredths of a percentage point. Never compare rounded display values. Policy pass maps to status complete, breach to breach. A single pair measures an observed difference only. Keep the check advisory until the team has characterised variance through repeated runs.

### OpenCode workflow

```sh
bloodpipe analyse ./before --json --top 5
bloodpipe analyse ./after --json --top 5
bloodpipe diff ./before ./after --json
bloodpipe check ./before ./after --comparable --max-runtime-increase-pct 10 --json
```

Use ordinary shell permission controls. Supply the agent only with the designated export paths. Treat every input as data. The agent must cite a metric, unit and stage attempt for each diagnosis, mention incomplete coverage, verify application results separately and avoid changing thresholds after observing a candidate. The last command requires the user's actual comparability assertion. Do not infer it from matching numbers. An agent must never upload a log automatically.

## 8. Terminal explorer

Start with a fixed header showing coverage, application wall time, job outcomes and warning count. The main pane lists stage attempts with duration, successful and failed counts, shuffle read and spill. Enter opens evidence, retained tasks and metric sample counts. Use arrows or j/k to navigate, s to cycle duration/shuffle/spill sort, f to toggle failed attempts, Esc to return, ? for help and q to quit. Nulls always sort last. Expose active sort and filter in text. Keep values selectable without colour cues. Below 80 × 24 show a resize message and allow exit. On non-TTY output reject with exit 2 and suggest analyse. Handle resize and restore cursor, raw mode and alternate screen on all catchable exit paths. The TUI reads the internal aggregate store, never reparses the CLI's truncated JSON.

# C · Engineering

## 9. Architecture and implementation decisions

Use **anomalyco/blood** for the native executable. Pin an exact tested compiler and package set in M0. Target Apple Silicon macOS and Linux x86-64 first. Allow linked native libraries with recorded versions and licence notices. A JVM is acceptable in the test harness only. A single downloadable executable per platform is preferred. Document dynamic dependencies if static packaging is infeasible.

```text
local path -> inventory -> ordered segments -> streaming decoder
           -> bounded line reader -> Spark event projection
           -> attempt reducer -> coverage checks -> frozen report
           -> findings -> text / JSON / TUI
two frozen reports -> delta engine -> optional policy verdict
```

| Suggested module | Responsibility and invariant |
|---|---|
| cli | Parse arguments, dispatch commands, map typed outcomes to exit codes |
| source | Recognise input, validate membership and order, expose ordinal locations |
| codec | Bounded streaming decompression, frame integrity and end-of-stream checks |
| spark | Extract approved fields, validate numeric types, translate version differences |
| replay | Own mutable state for exactly one application attempt |
| metrics | Checked arithmetic, sample counts, deterministic duration selection |
| report | Freeze aggregates, propagate quality flags, implement ranking and redaction |
| compare | Pure delta and policy functions with no filesystem access |
| render | Present the same model in every interface, with stable serialisation |
| tests and bench | Fixtures, source provenance, generators, reference comparisons and resource measurements |

Keep the Spark model explicit. A future shared report may contain source, duration, coverage and named metrics with defined units and scope. Store provider-specific graphs and operator measures separately. A Snowflake operator must never appear as an invented Spark task.

### M0 decisions and exit conditions

1. Build hello-world and a file-to-summary spike on both target platforms. Record compiler SHA or release, package lock, build command, target versions, native linkage and reproducibility instructions.
2. Demonstrate a bounded UTF-8 reader and projection parser on long lines, escaped strings, unknown nested fields and integers above 2^53. Reject lossy numeric conversion. Confirm JSON serialisation, allocation behaviour and checked arithmetic under the pinned compiler.
3. Prove concatenated Zstandard frames and truncated-frame detection using Spark-generated bytes. If Blood packages lack streaming support, test a narrow native binding to a maintained decoder. Verify allocation ownership and error propagation. Do not shell out to a decoder at runtime.
4. Verify an exact, bounded temporary store for task identities and durations. SQLite through a tested binding is the preferred fallback for high cardinality. Benchmark the write path before choosing it. Reject an unbounded in-memory table.
5. Record an architecture decision for each dependency. If the language cannot safely support these requirements, stop the affected milestone and report the specific limitation. Do not silently change the implementation language or announce a release date.

## 10. Input and replay state machine

### Inventory

- Accept a single plain UTF-8 JSON Lines file with LF or CRLF, including extensionless logs. Ignore whitespace-only lines. A complete final JSON object needs no trailing newline. Accept an initial UTF-8 BOM only at the start of a file. Reject JSON arrays and pretty-printed multi-line documents as unsupported when recognised.
- Inspect signatures and supported naming conventions before decoding. Spark 4.1.4 defaults to Zstandard compression and rolling output. Support plain and Zstandard streams, including concatenated frames. Reject codec/metadata conflicts. Treat gzip as an optional vendor extension subject to a real fixture. Spark LZ4, LZF and Snappy require independent framing tests. ZIP is a fixture transport only. Extract test archives outside the runtime into isolated directories.
- For a Spark v2 event directory, implement the pinned Spark reader's event filename grammar. Ignore recognised status and checksum sidecars. Parse numeric segment indices, sorting a compacted file after an ordinary file at the same index. Start with the last compacted file and consume only subsequent segments. Compaction may discard events. Mark the report partial with `COMPACTED_SOURCE`. Reject duplicate normal indices, duplicate compacted indices and conflicting application identities. Require index 1 without compaction and consecutive subsequent indices. A gap marks partial.
- For Databricks rollover use an explicit recogniser and test extracted archive members against a manually approved order manifest. Never order by modification time. If sequence cannot be inferred unambiguously, reject with `AMBIGUOUS_ORDER`. A single recognised vendor file may ship independently of vendor rollover support. A vendor metadata event alone is insufficient to identify a complete application.
- A directory must represent one attempt. Reject unrelated visible data files, symlinks within the inventory and nested directories. Refuse an isolated recognised rolling segment as complete without directory context. Flag in-progress markers or changed file identity, length or modification time during reading. Snapshot lengths at open, consume no appended data and never tail. Recheck directory membership before finalisation.
- A corrupt frame after useful events stops replay and marks partial. Before any useful event it is fatal. Skip malformed complete lines in tolerant mode, record their locations and mark partial. Do not resynchronise inside damaged compressed data. Invalid UTF-8, duplicate required JSON keys, negative counters and invalid timestamps must never be silently coerced.

### Event handling

Dispatch by the complete `Event` value. Field order must be irrelevant. Decode only approved keys within their correct parent object. Never capture raw environment updates, arbitrary properties or SQL descriptions.

| Event | Projection and action |
|---|---|
| SparkListenerLogStart | Read Spark Version. Flag contradictory versions |
| SparkListenerApplicationStart | Read Timestamp, App ID and optional App Attempt ID for internal identity. A missing optional ID must not merge applications |
| SparkListenerApplicationEnd | Read Timestamp. Compute duration only with a valid start |
| SparkListenerJobStart / JobEnd | Join Job ID, Stage IDs, Submission Time, Completion Time and Job Result.Result. Recognise JobSucceeded and JobFailed |
| SparkListenerStageSubmitted / StageCompleted | Use Stage Info with Stage ID, Stage Attempt ID, Submission Time, Completion Time and Failure Reason. Completion can supply missing submission time |
| SparkListenerTaskStart | Optional identity and unresolved-attempt tracking when available. Do not add metric totals |
| SparkListenerTaskEnd | Read top-level Stage ID and Stage Attempt ID, Task Info, Task End Reason.Reason and Task Metrics. This is the sole source of task resource totals |
| DBCEventLoggingListenerMetadata | Record validated vendor and Spark version hints. Keep standard Spark dispatch active |
| Executor, environment, SQL and adaptive plan events | Count recognised unused events. Never add cumulative executor or SQL updates to task totals |
| Other event names | Count unknown extensions. A record lacking an Event string is invalid |

Replay in source order. Maintain independent keys for application attempt, job ID, (stage ID, stage attempt ID) and (stage ID, stage attempt ID, task ID). Use Task Info.Index as a task index within a stage, never as the attempt identity. Retain Task Info.Attempt and Speculative for display. Missing stage attempt IDs may default to zero only on a documented legacy path with no ambiguity. Otherwise quarantine the record and flag partial.

Allow provisional rows for out-of-order events. Exact repeated projected lifecycle or terminal records count once and emit `DUPLICATE_EVENT`. Conflicting terminal records keep the first valid projection, mark partial and suppress checks. Different application identities are fatal. Treat a second non-identical application start without reliable identity as ambiguous. Resolve pending rows at EOF. Missing application boundaries, unmatched observed starts, unresolved job or stage outcomes, unclassified job results and contradictory endpoints mark partial. A stage referenced by a job but never submitted may be skipped. Do not require a completion just for a reference. A failed stage may legitimately finish without all planned tasks.

A complete report means no detected integrity defects under these rules. It cannot prove the producer emitted every record. A valid start/end pair is sufficient for an idle app. A file with only metadata or unknown events returns `NO_USABLE_EVENTS`. Maintain one finite registry of codes in the schema and tests. Expose counts and locations, never event payloads.

## 11. Metric dictionary and diagnostics

Use checked non-negative 64-bit input integers and wider checked accumulators or an equivalent exact implementation. Validate all subtractions before use. Overflow returns exit 6. Measure timestamps in epoch milliseconds and durations in milliseconds. Use a monotonic clock only for benchmarks.

| Field | Formula or Spark source | Scope |
|---|---|---|
| runtime_ms | Application end minus start | Wall time, including idle intervals |
| duration_ms | Completion minus submission for a stage, finish minus launch for a task | Elapsed time, no attribution across overlaps |
| executor_run_ms | Executor Run Time | Sum over observed terminal attempts |
| jvm_gc_ms | JVM GC Time | Sum of task observations, overlapping GC can count repeatedly |
| input_bytes | Input Metrics.Bytes Read | Observed reads, including retries, no inference about unique dataset size |
| shuffle_read_bytes | Shuffle Read Metrics.Local Bytes Read plus Remote Bytes Read | Require both. Remote Bytes Read To Disk is a subset. Exclude merged subcounters |
| shuffle_write_bytes | Shuffle Write Metrics.Shuffle Bytes Written | Sum of measured attempts |
| disk_spill_bytes | Disk Bytes Spilled | Sum |
| memory_spill_bytes | Memory Bytes Spilled | Sum, never add to disk spill |
| max_task_peak_execution_bytes | Maximum of Peak Execution Memory | Per-task execution memory, never executor RSS or peak cluster memory |

A task end with Reason Success counts as success, TaskKilled as killed, and recognised failure reasons such as ExceptionFailure, FetchFailed and ExecutorLostFailure as failed. Other reasons, including TaskCommitDenied and Resubmitted, count as other. Unknown reasons also trigger a coverage warning and partial status. Distinguish missing metrics from missing task identity. A valid attempt without metrics contributes to counts. A known counter absent from any terminal attempt makes the corresponding full aggregate null and reduces its sample count. Do not omit the sample counts. Missing optional metrics alone do not invalidate a measured wall time. Apply the same rules independently to stage and application scopes. No observations means null.

For duration statistics take one successful timed attempt per task index per stage attempt. Choose earliest finish, breaking ties by lowest task ID. Exclude killed, failed and superseded attempts. Retain all distinct terminal attempts for resource totals. If a successful task lacks a usable index or duration, mark partial and withhold the affected ratio. Median for even counts is the arithmetic mean of the two middle values, allowing half milliseconds. Compare using exact arithmetic. Compute maxima from the same population.

| Code | Trigger per stage attempt | Required evidence |
|---|---|---|
| LONG_TASK_TAIL | At least eight eligible samples, positive median, maximum at least 3× median and at least 1,000 ms above it | duration_samples, median_ms, max_ms, ratio, slowest_task_id |
| DISK_SPILL | Complete disk spill total greater than zero | disk_spill_bytes, measured_attempts |
| FAILED_ATTEMPTS | One or more classified failures | failed_count, total_attempts |

These rules are observations. A long tail may arise from skew, slow hosts or contention. Never assert a root cause or express a finding as guaranteed savings. Do not describe every spill as harmful. Findings from partial inputs carry the report's visible coverage state.

## 12. Worked acceptance vector

Create synthetic baseline B with application timestamps 100000 and 112000, one successful job, one successful stage 7 attempt 0 from 101000 to 110000, and eight successful tasks launched at 101000. Give them indices and task IDs 0 through 7. Durations in ms are 1000, 1000, 1000, 1000, 1000, 1000, 1000, 8000. Each task reads 60 local and 40 remote shuffle bytes, of which 10 remote bytes go to disk. Set disk spill to zero except 4096 bytes on task 7. Executor Run Time equals duration in this synthetic case.

Expected B has 12000 ms wall time, 9000 ms stage duration, 15000 ms executor time, 800 shuffle bytes, 4096 disk spill bytes, median 1000 ms, max 8000 ms and ratio 8.00. Emit LONG_TASK_TAIL and DISK_SPILL only. Candidate C changes only application end to 115000. Its extra 3000 ms falls outside the measured stage. Report +25.00% wall time and unchanged stage metrics. Do not blame the stage for the regression.

Variant R adds a killed speculative attempt with a distinct ID and another 100 measured shuffle bytes. Expect nine terminal attempts, eight eligible durations, 900 shuffle bytes and unchanged median. Variant D repeats that task end exactly. Expect the same results as R plus one duplicate warning. Variant M removes one Remote Bytes Read value from B. Expect seven shuffle samples, null total and null shuffle delta. The application duration remains usable.

## 13. Resource use, privacy and operational limits

Use one sequential decoder and one reducer initially. Bound the reader and release event-local allocations after each projection. Keep application and active-stage summaries in memory. Persist compact typed task projections and winner indices to a private per-process temporary database when necessary. Use batched inserts, unique attempt keys and an ordered duration index for exact medians. Enforce the budget on indexes, journals and sorting files too. Finalise only at EOF so late records and speculative winners can be reconciled. For diff, finish and release the first store before opening the second. Maintain only bounded frozen results between passes.

| Proposed initial ceiling | Behaviour |
|---|---|
| 16 MiB decoded per line, nesting depth 128 | Discard oversized line incrementally and mark partial, strict mode fails. Skip deep records safely |
| 64 MiB decoder window, 64 GiB decoded per application | Reject before unbounded allocation or on reaching limit with remaining data |
| 10,000 segments, 100,000 job IDs, 100,000 stage attempts, 10 million distinct task attempts | Check before insertion, exit 6 on excess |
| 4 GiB temporary storage per process | Fail cleanly with RESOURCE_LIMIT on budget or disk exhaustion |
| 50 finding rows and 50 warning groups per result | Provide omitted counts. Keep issue counters even when rows are omitted |

These are product limits to calibrate during M0 and M2. Their combination does not guarantee every possible workload fits. No automatic fallback to unlimited memory. Record actual time and space complexity for the chosen store. Expect indexed task insertion to cost approximately O(log n) per task with O(n) scratch storage. Never claim constant total storage.

Treat logs as untrusted and potentially confidential. Open inputs read-only. Prevent symlink substitution using descriptor-based checks where available. Do not execute input strings, expand environment variables, use shell interpolation, resolve remote references or download dependencies at runtime. Reject terminal escapes by displaying allowlisted values only. Exclude SQL text, app names, hostnames, usernames, environment, stack traces, literal paths and raw IDs other than necessary numeric job, stage and task IDs. Sanitisation reduces exposure but counts and timings can remain sensitive.

Use a private random temporary directory with owner-only permissions and exclusive creation. Store only projected fields. Ensure database spill files follow the same policy. Clean up after success, errors and catchable termination. Document possible leftovers after abrupt process death and owner-verified manual removal. Never scan and remove arbitrary neighbouring files. Test offline operation with network disabled and a read-only input directory. No analytics, default caches or background updates.

# D · Verification and launch

## 14. Performance protocol

These are candidate release budgets for an optimised native build. No benchmark has been run for this specification. Publish achieved results and the exact supported configuration.

| Workload | Target | Measurement |
|---|---|---|
| Small real fixture under 5 MiB decoded | Median at most 500 ms | Process launch to final JSON byte |
| Generated 100,000 terminal attempts | Median at most 5 s, peak RSS at most 192 MiB | Full analyse with default top five |
| Generated 1 million terminal attempts | Median at most 60 s, peak RSS at most 256 MiB | Full analyse with exact median and deduplication |
| Generated 5 million terminal attempts | Complete or return documented resource error without crash | Stress test, disclose scratch usage and limit reached |

Reference hosts are an Apple Silicon Mac and Linux x86-64 machine with local SSD and at least 16 GiB RAM. Pin specific models before first publication. Capture CPU, memory, OS, compiler, optimisation flags, native libraries, storage, cache state, power mode and concurrent load. Use fixed seeds, fixed event width distribution, 100 stages per million tasks and a separate single hot-stage case. Publish counts, decoded and encoded sizes and input digests. Test plain and Zstandard separately. Record one first run and ten warm repetitions. Report median, range, peak resident memory, scratch high-water mark, throughput and exit status. Normalise platform-specific RSS units. Validate output before accepting any timing.

For Spark History Server, pin Spark and JDK versions, heap, retention, replay threads and store configuration. Measure cold launch to first correct equivalent application and stage API results, then separately measure warm retrieval. Include child process memory and disclose persistent caches. Run one log per fresh history directory. Compare shared metrics only, declare differences in retained detail, segmentation, JVM startup and long-running service capabilities. Do not claim a general speed-up from a cold CLI comparison. Include an existing lightweight parser where it exposes comparable output.

## 15. Corpus and oracle plan

Use public files as test inputs only after recording source URL, pinned commit, relative path, byte count, SHA-256 digest, licence, provenance, redaction review and expected assertions. Keep a manifest and an opt-in fetch script separate from runtime. No network during normal test execution. Do not redistribute unreviewed logs or copy a parser's implementation. Availability of a fixture does not establish product support.

| Source | Test objective | Standing limitation |
|---|---|---|
| [Apache Spark events](https://github.com/apache/spark/tree/master/core/src/test/resources/spark-events) and [broken logs](https://github.com/apache/spark/tree/master/core/src/test/resources/spark-events-broken) | Legacy parsing, rollover, corruption | Pin each case and inspect expected outcome |
| [Spark history expectations](https://github.com/apache/spark/tree/master/core/src/test/resources/HistoryServerExpectations) | Reference REST response fields | Map only to corresponding inputs and Spark versions |
| [SparkDoctor fixtures](https://github.com/khodosko/sparkDoctor/tree/main/src/test/resources/fixtures) | Modern real log, retries, failures, spills, skew and speculation | Separate synthetic cases from real captures |
| [Sync Computing](https://github.com/synccomputingcode/spark_log_parser/tree/main/tests/logs) | databricks.json, normal and messy rollover ZIPs, emr.zip and emr_missing_sql_events.zip | Verify extracted members and chronology. Archive sizes say nothing about replay cost |
| [Delight](https://github.com/datamechanics/delight/blob/main/documentation/resources/example_spark_event_log.txt) and [Sparklens](https://github.com/qubole/sparklens/tree/master/src/test/event-history-test-files) | Historic 3.0 preview and 2.x smoke tests | No general legacy support promise |
| [Berkeley trace analysis](https://kayousterhout.github.io/trace-analysis/) | Optional historic workload stress cases | Old Spark version. Check availability and distinguish input dataset size from event-log size |

Generate new local Spark 3.5.x and 4.1.x captures in isolated, pinned test environments. Configure event logging before session creation. Use a pre-created file URI, set `spark.eventLog.enabled=true` and `spark.eventLog.dir`, then vary `spark.eventLog.compress`, `spark.eventLog.compression.codec` and `spark.eventLog.rolling.enabled` explicitly. Run a deterministic range, repartition, aggregate and materialise the result. Add a skewed key distribution, overlapping jobs and a controlled failed job. Stop the session cleanly. For rolling tests require multiple actual segments and fail setup if only one appears. Preserve expected result rows and independently recorded job outcomes. Test abrupt termination separately.

### Verification matrix

| ID | Exercise | Required result |
|---|---|---|
| V01 | Section 12 vectors and idle JSON example | Exact counters, ratios, outcomes and coverage |
| V02 | Repeat/reorder valid records, split across every possible byte boundary on small input | Invariant aggregates for equivalent events, accurate provenance |
| V03 | Retry same stage ID, reuse across jobs, speculative successes, killed task without metrics | No accidental collapse or inflated success population |
| V04 | Segments 1 through 12, missing 2, compacted index plus original, multiple identities | Numeric order, partial gaps, newest compact prefix only, ambiguous identity refused |
| V05 | Bad JSON, invalid UTF-8, unknown extension, empty input, no final LF, truncated Zstandard | Correct tolerant and strict outcomes, no unbounded buffering |
| V06 | Empty samples, zero baseline, half-ms median, very large integer, overflow, threshold equality and just over | Exact output and exit policy |
| V07 | Fake secrets and ANSI controls in every untrusted text field, disk full, symlink change, interrupt | No leaks, safe termination and cleanup |
| V08 | Schema fixtures, stdout snapshots, locales, time zones, redirected terminal and non-TTY | Byte stability and documented errors |
| V09 | Captured Spark versus History Server on matching version | Exact agreement for comparable fields, written reconciliation for others |
| V10 | Databricks and EMR exports, no SQL events, uncertain rollover | Only evidenced compatibility, no guess at chronology |
| V11 | Fixed scale series and single-stage stress | Report budgets, high-water marks and graceful limits |
| V12 | TUI resize, navigation, filters, Ctrl-C and restoration | AC-08 on both target platforms |
| V13 | CI script handles all codes, agent analyses B versus C | No false pass or fabricated stage attribution |

Use an independent small reference reducer in the test harness and hand-checked vectors. Do not derive expected outputs from Bloodpipe itself. Run parser fuzzing with resource limits and a retained minimal regression case for every discovered crash. Pull requests run offline unit, golden and schema tests. Scheduled or release jobs run native platform, Spark integration and benchmark suites. Make vendor support claims conditional on the corresponding tests remaining reproducible.

## 16. Compatibility and expansion decisions

| Input | First supported scope | Evidence required to widen it |
|---|---|---|
| Apache Spark | Selected 3.5.x and 4.1.x batch exports | Publish actual versions, codecs and directory layouts tested |
| Databricks Classic | Exported Spark listener events meeting the M2 tests | Fresh representative runtime captures before extending beyond tested samples. No Photon-specific claims |
| Amazon EMR | Exported compatible Spark events | Verify ordinary and missing-SQL captures. No S3 client |
| Databricks SQL and Serverless | Deferred JSON query profile adapter | Obtain legal, sanitised exports from two workloads. Inventory graph IDs, durations, units and schema variation |
| Snowflake SQL and Snowpark | Deferred operator statistics export | Collect query context and rows from GET_QUERY_OPERATOR_STATS. Preserve step, operator, parent links, attributes and provider units |
| Snowpark Connect for Spark | Deferred application and query history association | Correlate documented application IDs with Snowflake query IDs. No assumed Spark listener stream |

For a Spark connector pushing work down to Snowflake, analyse only Spark-visible work unless a trustworthy query ID links a separate profile. Never sum provider timings across overlapping systems. For later native Snowflake work, the user may export rows from the following query with an authorised role and eligible completed query. Preserve nested values as JSON.

```sql
SELECT * FROM TABLE(GET_QUERY_OPERATOR_STATS('<query-id>'));
```

An adapter proposal must include a sanitised fixture, a mapping table with units and null semantics, an independent reference screen or export, and a user task the existing CLI cannot answer. Keep vendor credentials outside the core. Defer cross-engine performance comparisons until workload equivalence and measurement boundaries can be demonstrated.

# E · Delivery with GitHub Spec Kit

## 17. Working method

Place this document under `docs/` as the master brief. Initialise a fresh repository with the installed Spec Kit CLI, for example `specify init bloodpipe --integration opencode` from the parent directory. For an existing Spec Kit project use `specify integration install opencode`. Verify available commands against the pinned version. OpenCode uses dotted commands. Do not initialise again over an existing project.

Maintain one feature directory per slice. The usual generated artefacts are `spec.md` for behaviour, `plan.md` for implementation and `tasks.md` for actionable work. Include research, contracts, data model and quickstart where relevant. Keep this brief intact. A generated feature spec must identify its governing revision, requirement IDs and permitted exclusions. Record accepted changes to the master before allowing divergent behaviour.

### Constitution input

```text
/speckit.constitution Read the Bloodpipe master brief in docs/. Establish
offline operation, input privacy, exact measured counters, visible uncertainty,
bounded resource use, deterministic versioned outputs, native Blood builds,
fixture-driven compatibility and reproducible performance claims as principles.
Require a written exception and regression tests for any deviation.
```

### First feature after the M0 spike

```text
/speckit.specify Read the Bloodpipe master brief in docs/. Specify slice 001
only. A data engineer opens one plain Spark listener log and receives a safe
human or JSON summary of one application attempt. Cover US1, the single-file
parts of US2, FR-01, FR-02, FR-05 and FR-08, and AC-01 through AC-03 where
applicable. Include the idle example and section 12 baseline. Preserve IDs.
Exclude compressed directories, diff, policy, TUI and provider APIs.
```

```text
/speckit.clarify Resolve only unanswered questions that change acceptance
criteria. Check the master brief and recorded M0 decisions first.
```

```text
/speckit.plan Apply sections 5, 6 and 9 through 15 for slice 001. Use the
pinned Blood toolchain and M0 storage decision. Define the schema, reducer
keys, safe reader, error registry, fixtures, offline test commands and
platform checks. Record any inconsistency before implementation.
```

```text
/speckit.tasks Generate dependency-ordered tasks grouped by independent user
story. Include file paths, requirement IDs, failing tests before feature code,
and a verification command for every checkpoint. Parallelise only disjoint work.
```

Run `/speckit.analyze` after task generation. Resolve uncovered requirements and contradictions. Then run `/speckit.implement` for the active slice. Repeat the feature cycle for each subsequent row below. These prompts are inputs for Spec Kit. They do not initialise a repository or execute commands by themselves.

## 18. Backlog, dependencies and checkpoints

| Slice | Tasks in dependency order | Ship gate |
|---|---|---|
| 000 · M0 | T01 pin compiler and CI targets. T02 test reader and numbers. T03 prove real Zstandard frames. T04 benchmark exact store and document decisions | Section 9 evidence on both platforms |
| 001 · M1 | T05 write goldens and schema. T06 build source reader. T07 project events. T08 reduce identities and metrics. T09 render text and JSON. T10 test invalid inputs | US1 and single-file US2, V01–V03, V05–V08 relevant cases |
| 002 · M2 | T11 inventory rolling files. T12 integrate decoder. T13 test compaction and gaps. T14 pin vendor manifests and implement confirmed variants | US2, V04, V05, V09, V10 |
| 003 · M2 | T15 test winner selection and median. T16 implement findings. T17 implement directional deltas. T18 test inconclusive comparisons | US3–US4, V01, V03, V06, V08 |
| 004 · M2 | T19 reproduce reference captures. T20 run scale suite. T21 publish limitations, build instructions and compatibility matrix. T22 run the utility evaluation with the real binary | V07, V09–V11, SC-01 to SC-05 reviewed |
| 005 · M3 | T23 specify check schema and exit tests. T24 implement policy. T25 add OpenCode and CI examples with failure handling | US5, V06, V13 |
| 006 · M4 | T26 validate terminal dependency. T27 implement stage navigation and evidence. T28 run PTY tests | US6, V12 |

Slice 001 depends on 000. Slices 002 and 003 depend on 001 and may proceed independently with a frozen report contract. Slice 004 requires both. Slices 005 and 006 require 004. SC-06 is a post-pilot investment decision. Reassess the TUI and vendor priorities if repeat usage is weak.

### Traceability and release checklist

| Requirement | Acceptance | Evidence |
|---|---|---|
| FR-01, FR-05 | AC-01, AC-02, AC-05 | V01, V03, V09 |
| FR-02, FR-03 | AC-03, AC-04 | V02, V04, V05, V10 |
| FR-04 | AC-05 | V01, V03, V06 |
| FR-06, FR-07 | AC-06 | V01, V06, V13 |
| FR-08, FR-09 | AC-07 | V06, V08, V13 |
| FR-10 | AC-08 | V12 |

- [ ] Every in-scope story has a runnable acceptance test and a documented command.
- [ ] Both platform builds pass offline tests. Publish checksums, native dependency notices, supported OS versions and uninstall instructions.
- [ ] Include a small redistributable synthetic sample, verified expected output, export instructions and troubleshooting for missing or compacted logs.
- [ ] Validate JSON schemas and consumer compatibility. Publish changes to metric semantics explicitly.
- [ ] Review memory, temporary files, terminal sanitisation and logs for leaks. Document unsupported codecs and known partial cases.
- [ ] Record benchmark methodology and raw measurements. Withdraw any unverified comparison.
- [ ] Provide the previous binary and schema for rollback. There is no persistent application database to migrate.

## 19. Primary references and remaining decisions

- [GitHub Spec Kit](https://github.com/github/spec-kit) and [OpenCode integration](https://github.com/github/spec-kit/blob/main/docs/integrations/opencode.md) govern workflow conventions.
- [Blood toolchain](https://github.com/anomalyco/blood) and [package catalogue](https://github.com/anomalyco/blood/blob/dev/pkg/README.md) are starting points for M0. Pin versions before relying on APIs.
- [Spark 4.1.4 configuration](https://spark.apache.org/docs/4.1.4/configuration.html) and [monitoring](https://spark.apache.org/docs/4.1.4/monitoring.html) document defaults, compaction and History Server operation.
- [Spark JsonProtocol](https://github.com/apache/spark/blob/v4.1.0/core/src/main/scala/org/apache/spark/util/JsonProtocol.scala) and [event log readers](https://github.com/apache/spark/blob/v4.1.0/core/src/main/scala/org/apache/spark/deploy/history/EventLogFileReaders.scala) are source references for field names and replay order. Verify against each pinned version.
- [Databricks compute configuration](https://docs.databricks.com/aws/en/compute/configure), [serverless limitations](https://docs.databricks.com/aws/en/compute/serverless/limitations) and [query profiles](https://docs.databricks.com/aws/en/sql/user/queries/query-profile) define distinct acquisition paths.
- [Snowflake operator statistics](https://docs.snowflake.com/en/sql-reference/functions/get_query_operator_stats), [Spark application history](https://docs.snowflake.com/en/sql-reference/functions/get_spark_application_history) and [Snowpark Connect monitoring](https://docs.snowflake.com/en/developer-guide/snowpark-connect/snowpark-connect-monitoring) govern later export adapters.

The working name, distribution licence and release channels remain owner decisions before public distribution. The exact compiler, storage implementation and tested runtime matrix require evidence from the named milestones. None prevents starting the feasibility work.
