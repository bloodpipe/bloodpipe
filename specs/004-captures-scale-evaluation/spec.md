# Feature specification: reference captures, scale suite, compatibility matrix and utility evaluation (slice 004)

**Feature directory**: `specs/004-captures-scale-evaluation` (the project works on `main`; no feature branch)

**Created**: 2026-12-31

**Status**: Specified, clarified, planned, broken into tasks and analysed clean; the owner decided escalations E1 to E4 on 31 December 2026, each as proposed, and later the same day narrowed the published comparison to 1M, adopted a stopping rule for repetitions and planned community results (superseding E4 and the 5M and 10M part of E1). Measuring tasks wait for the merges listed under "Depends on".

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 31 December 2026, in particular: the utility evaluation on public data in place of pilots, SC-01, SC-06 and T22 replaced (29 December 2026); the History Server direction and `docs/utility-gate-2.md` with its resource criteria 6 and 7 for the Blood build in slice 004 (30 December 2026); the release channels (31 December 2026), which make this slice's benchmarks and compatibility matrix the precondition of the first release (`docs/plan.md` REL1); and **"Accepted change, 31 December 2026 (owner decision on the History Server comparison, sections 14 and utility gate 2)"**: the published comparison runs last, on an idle machine (one-minute load at most 1.0 per repetition), with the History Server run natively on the same host from the pinned Spark 4.1.4 binary distribution on a pinned JDK 21, reading the same files from the same disk; results are stated as "on this machine, the History Server took X and Bloodpipe took Y"; the container baseline in `bench/results/shs-baseline.md` is a superseded earlier record; and **"Accepted changes, 31 December 2026 (owner decisions on slice 004, `specs/004-captures-scale-evaluation/`)"**: the native, idle-machine comparison is section 14's publication method, macOS arm64 on this host is the primary reference and Linux x86-64 is secondary from GitHub-hosted `ubuntu-24.04` runners on three separate days with the spread published, Zstandard only at 5M and 10M, labelled as not pinned hardware (E1); the full protocol on every case including 5M and 10M (E4, since superseded); the utility evaluation with 10 runs per task and arm, about 570 sessions (E3), the `api` arm's helper backed by `bloodpipe serve` so 001c merges before this slice closes (E2), and the History Server arm native. Brief section 18's T22 row names the utility evaluation; and **"Accepted changes, 31 December 2026, later (owner decisions on the scope of the published comparison)"**, which supersede E4 and the 5M and 10M part of E1: published timings, for both tools on macOS and Linux, cover only `n100k`, `n1m` and `hot1m` in every variant; the 10M ceiling and the 4 GiB scratch limit stay requirements, verified untimed, and `hot10m-over` must still end with `RESOURCE_LIMIT`; each cell has one first run and 5 to 10 warm repetitions under a stopping rule fixed before the final session; and a community results page follows the first release, its public call drafted for the owner's approval. Constitution 1.4.1.

**Milestone and backlog**: M2; brief section 18, slice 004, tasks T19 to T22 (T22 as replaced); `docs/plan.md` S004; the README's benchmark section (`docs/plan.md` R1, "the benchmark section waits for S004").

**Input**: "Slice 004 of Bloodpipe (brief T19 to T22 as revised): reproduce reference captures (Spark 3.5.x and 4.1.x including History Server agreement, V09); the section 14 scale suite and gate 2's resource criteria (startup at most a tenth of the History Server's to the same answers, memory at most a quarter) measured with `bench/` on the reference hosts, including both 10M-task shapes and the History Server's own figures; publish limitations, build instructions and the compatibility matrix (which inputs, versions, codecs and vendors are tested, from fixtures and goldens); T22 as replaced: rerun the utility evaluation (U1 tasks) with the real Blood binary's `api` and `analyse` arms against `jq` and the History Server, under `docs/utility-gate-2.md`'s agent criteria, publishing every result; and the README's Performance section: what it may say and from which raw data. Brief section 14's honesty rules govern."

## Scope

Requirement IDs from the brief keep their brief numbering. Requirements this spec adds carry a prefix naming their subject: `REF` (reference captures and V09, T19), `SCL` (the section 14 scale suite, T20, V11), `HST` (reference hosts, environment capture and the idle-machine gate), `SHC` (the native History Server comparison and gate 2's criteria 6 and 7), `PUB` (limitations, build instructions, the compatibility matrix and the README, T21), `EVL` (the utility evaluation, T22 as replaced), `SEC` (the V07 review) and `SO` (measurable outcomes beyond the brief's SC list, continuing from slice 003's SO-24).

| Kind | In scope |
| --- | --- |
| Stories | Story 1 (reproduce the reference captures and their History Server agreement); story 2 (the scale suite against section 14's budgets); story 3 (the native History Server comparison, gate 2 criteria 6 and 7); story 4 (the compatibility matrix, limitations and build instructions); story 5 (the utility evaluation); story 6 (Linux x86-64 secondary figures). |
| Requirements | REF-01 to REF-08, SCL-01 to SCL-10, HST-01 to HST-08, SHC-01 to SHC-10, PUB-01 to PUB-10, EVL-01 to EVL-12, SEC-01 to SEC-02. |
| Product criteria | SC-01 and SC-06 as replaced; SC-02, SC-03 and SC-04 reviewed across every input form; SC-05 decided. |
| Verification | V07, V09, V10 and V11 (brief section 18, slice 004 ship gate), and the agent half of V13 (no fabricated stage attribution on candidate C) through the evaluation. |
| Backlog | T19 (reproduce reference captures), T20 (run the scale suite), T21 (publish limitations, build instructions and the compatibility matrix), T22 as replaced (run the utility evaluation and publish every result). |
| Depends on | Slice 001a (merged); 001b (`api`, on branch `001b-api`); 002 (rolling, compressed and vendor inputs, on branch `002-rolling`); 003 (merged); 001c (`serve`), for the `api` arm's helper (E2), which must merge before the V07 review and the binary freeze because the frozen binary must contain `serve`. Brief section 18: "Slice 004 requires both" 002 and 003. |

### Permitted exclusions

The slice excludes the following, each with its basis:

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| Timing or publishing the 5M and 10M cases for either tool, and quoting the ceiling checks as performance. | Brief, accepted changes of 31 December 2026 (later). | Untimed ceiling checks only (SCL-08, T037). |
| New product behaviour: any change to `analyse`, `diff`, `api` or `serve` output, flags or exit codes. | Section 18: T19 to T22 verify and publish; they add no command behaviour. A defect this slice finds is fixed in the owning slice's module under that slice's rules, with a regression test (SEC-02, REF-07). | Owning slices. |
| Changing a resource ceiling. | Constitution V: a ceiling changes only by a recorded decision with measurements. This slice supplies the measurements (SCL-08, REF-05) and records a decision only if one is needed. | A new ADR if a measurement calls for it. |
| `check`, its policy and agent or CI recipes. | Section 18, slice 005. | Slice 005. |
| `tui` and V12. | Section 18, slice 006. | Slice 006. |
| Building, signing, attesting and publishing release binaries, the install script and the Homebrew tap. | `docs/plan.md` REL1, owned by the release-pipeline work; this slice supplies the benchmarks and the compatibility matrix that REL1 waits for, and the build-from-source instructions. | REL1. |
| A general speed-up claim, or any comparison across hosts, cases, variants or configurations in one claim. | Section 14 ("Do not claim a general speed-up from a cold CLI comparison"); `bench/README.md` honesty rules; the accepted change of 31 December 2026 ("on this machine, the History Server took X and Bloodpipe took Y"). | Not planned. |
| Compatibility claims beyond the pinned fixtures: Spark versions other than 3.5.10 and 4.1.4, Databricks runtimes and EMR releases other than the tested samples, Photon, serverless and SQL warehouse profiles, emitter envelopes. | Section 16; constitution VIII; `specs/002-rolling-and-compressed/spec.md` permitted exclusions. The matrix lists them as untested. | Later captures. |
| Wall-time claims from agent sessions as a performance measurement of any tool. | Agent sessions are dominated by model latency and run while agents run, which the accepted change of 31 December 2026 excludes from published comparisons. Agent wall time is reported as session time for SC-01 only (EVL-07). | Not planned. |
| Interviews, pilot users and usage tracking. | Accepted change of 29 December 2026; SC-06 as originally written. | Not planned. |

## Clarifications

### Session 2026-12-31

The specifying session answered these questions itself from the sources: the brief and its accepted changes (including the owner decision of 31 December 2026 on the History Server comparison), constitution 1.3.0, `docs/plan.md`, `docs/utility-gate.md` and `docs/utility-gate-2.md`, `eval/AGENT.md`, `eval/tasks.md`, `eval/results/U0.md`, `U0-run2.md` and `U3.md`, `bench/README.md`, `bench/run.py` and `bench/results/shs-baseline.md`, `docs/research/log-availability.md` and `existing-tools.md`, `fixtures/README.md`, `goldens/README.md`, ADRs 0001 to 0009 (and 0010 on branch `002-rolling`), and the specs of 001a, 001b, 001c, 002 and 003. Each answer gives its source. **Decided** marks a product decision the owner took on 31 December 2026 (E1 to E4, each as proposed).

#### Reference captures (T19, V09)

- Q: What does "reproduce reference captures" require, given that a recapture never reproduces the same bytes? → A: Rerunning `fixtures/capture/capture.sh` for every case of both pinned images (3.5.10 and 4.1.4) and asserting structure, not bytes, as `fixtures/README.md` says ("assert on structure, counts, and expected rows"): identical `expected/results.json` rows; identical job outcomes per job group in `job-status.json`; the same event-type multiset up to the counts the workload fixes; segment counts at or above each case's minimum; Spark's own decoded digest equal to the scan decoder's; and `scan.py` passing. The committed captures stay the test inputs; the reproduction is evidence that the recipe still produces equivalent logs, and its outputs stay in the gitignored `fixtures/.work/`. (Brief section 15; constitution VIII "lapses if those tests stop being reproducible".)
- Q: Which History Server checks V09 needs for Spark 3.5.10 captures, when the goldens come from History Server 4.1.4 only? → A: V09 says "on matching version". The 4.1.4 goldens already serve `api` (which answers as History Server 4.1.4 for every input, 3.5.10 logs included). For `analyse`, V09 compares its comparable fields with a History Server of the log's own version: 4.1.4 logs against the committed 4.1.4 goldens (slice 002's SO-11 already does this); 3.5.10 logs against a new, smaller golden set from the pinned 3.5.10 image's History Server, captured by `goldens/capture.py` with the 3.5.10 image and limited to the endpoints the reconciliation reads (jobs, stages with `details=false`, and the application). The 3.5.10 goldens are expectations for V09 only, never for `api`. (Brief section 15 V09; constitution IX.)
- Q: Which fields are "comparable" in the V09 reconciliation? → A: Slice 002's SO-11 list, applied to every FX1 capture of both versions: job outcomes, stage attempts and their outcomes, task counts per stage attempt by outcome, and per-stage totals of executor run time, JVM GC time, input bytes, shuffle read and write bytes, and memory and disk spill. Every other field difference gets a written semantic reason in the reconciliation file, or blocks the compatibility claim for that input (SC-02).
- Q: Is the Zstandard level-21 capture part of this slice? → A: Yes. ADR 0003 and slice 002's clarification leave the 64 MiB window's memory cost to slice 004's level-21 capture. A pinned 4.1.4 capture with `spark.io.compression.zstd.level=21` (Spark's own key; the window follows the level) is added as a generated case, and `analyse` and `api` peak RSS on it is measured. If the measured peak breaks section 14's budget at the case's size, a decision is recorded against ADR 0003 before any claim; otherwise the ceiling stands with its measurement recorded (constitution V).

#### Scale suite (T20, V11, SC-05)

- Q: What are "both 10M-task shapes"? → A: Section 14's two shapes at section 13's ceiling of 10 million distinct task attempts: `n10m`, 10,000,000 terminal attempts over 1,000 executed stages (100 stages per million), and `hot10m`, 10,000,000 attempts in one stage. Each holds exactly 10,000,000 task ends and 10,000,000 task starts, so it reaches but does not exceed 001a's two counters (its spike's 10,007,352 ends tripped the ceiling; the generator must hit the count exactly). `n10m` decodes to about 64.2 GB (59.8 GiB), under the 64 GiB per-application ceiling. A third limit case, `hot10m-over`, adds one task end and must end with `RESOURCE_LIMIT`, exit 6 (V11 "graceful limits").
- Q: Which budgets apply to the 5M and 10M cases? → A: Section 14 sets only "complete or return documented resource error without crash" for 5M and gives no row for 10M; the same rule applies to both 10M shapes, with scratch high-water mark, peak RSS and the limit reached (if any) disclosed. No time or memory budget is invented for them.
- Q: What is the "small real fixture under 5 MiB decoded"? → A: Every committed FX1 capture whose decoded size is under 5 MiB, both versions and every codec, plus the eval cases; each is measured, and the budget (median at most 500 ms) applies to each. A real fixture is one Spark wrote, not a generated log.
- Q: Which commands does the scale suite time? → A: `analyse PATH --json` (section 14's "full analyse with default top five"), and `api` for the ten queries Q01 to Q10 of `bench/README.md`. `diff` is measured once per case pair for peak RSS only, against slice 003's SO-23 rule, and is not a budget row.
- Q: Should Bloodpipe-only budget measurements (no History Server) also wait for the idle machine? → A: Yes. The accepted change binds the History Server comparison, but the same honesty rule (`bench/README.md`: "record anything that makes a number less comparable") and the guiding principle of one comparable record favour one published set. Every published macOS figure, budgets and comparison alike, comes from the final idle-machine session (SHC-09). Earlier runs are rehearsals: they validate the harness and are kept unpublished in `bench/.out/`.

#### Reference hosts and the idle machine

- Q: Which macOS host is the reference? → A: The host the owner names before the final session, pinned by model identifier, chip, core counts, memory, storage and OS build, recorded in every raw result (section 14: "Pin specific models before first publication"). The default is the Apple M2 (`Mac14,2`, 24 GiB) that measured the superseded baseline; changing it is the owner's choice and needs no spec change, because every figure is stated "on this machine".
- Q: What makes the machine "idle"? → A: The accepted change's two conditions, made checkable: before each repetition the harness records the one-minute load average and rejects the repetition if it is above 1.0; and a preflight refuses to start while any container runtime, `docker` or `colima` VM, `blood` build or test, Java process other than the one under test, or agent session (`opencode`, `claude`) is running. A rejected repetition is retried after a wait, up to a bounded number of times, and every rejection is recorded with its load; a cell that cannot collect its repetitions is reported as incomplete, never filled from a loaded run. Because an agent session is itself "an agent running", the final session is started by the owner as one unattended script, after closing agent sessions (SHC-09, HST-05).
- Q: How are comparable Linux x86-64 numbers obtained, when this machine is macOS arm64? → A: Linux figures are secondary, from GitHub-hosted runners that do not count as pinned hardware and are labelled so (owner decision E1, recorded in the brief's accepted changes on slice 004). The method: GitHub-hosted `ubuntu-24.04` x86-64 runners (4 vCPUs, 16 GiB, SSD), launched by a manual-dispatch workflow that runs the same harness, the same native History Server distribution and the same idle gate inside the runner. Their variance is characterised by running the Linux suite on three separate runner instances on separate days, recording each runner's CPU model, and publishing the between-runner spread next to every Linux figure; a Linux figure is quoted only as "on a GitHub-hosted runner with CPU X". What this forfeits: a pinned hardware model (runners vary by CPU generation), control of neighbouring load on the shared hypervisor (the in-runner load gate sees only the guest), cache and power state, and disk capacity: a standard runner has about 14 GB free (about 30 GB after removing preinstalled toolchains), so the 5M and 10M cases run in the Zstandard variant only on Linux, generated and deleted one at a time, and the plain and rolling variants of those cases, and `hot10m-over` (plain, about 48 GB), are macOS-only. Docker and containerd run as services on these runners; the workflow stops them before measuring and records that it did, so the idle gate's preflight can pass. **Decided** (E1): as proposed; a dedicated, pinned Linux host was not chosen. **Superseded in part later on 31 December 2026**: no 5M or 10M case runs on Linux either; the Linux runs cover `n100k`, `n1m`, `hot1m` and the small real captures.

#### The native History Server

- Q: How is the History Server pinned when it runs natively? → A: The Apache Spark 4.1.4 binary distribution (`spark-4.1.4-bin-hadoop3.tgz`) from the Apache archive, checked against Apache's published SHA-512 and its detached signature against the Spark `KEYS` file, with both digests recorded in a committed lock file; and Eclipse Temurin 21.0.12.1 (the JDK in FX1's 4.1.4 image) for macOS aarch64 and Linux x64, checked against Adoptium's published SHA-256 and recorded in the same lock. The download is an opt-in network script, separate from every test run; the extracted trees live in the gitignored `bench/.out/` (brief section 15's opt-in fetch rule; constitution I for the test run).
- Q: Which History Server configuration is pinned? → A: The superseded baseline's, so the two records can be compared by a reader: `SPARK_DAEMON_MEMORY=2g` (sets `-Xmx2g`), default G1, `spark.history.fs.update.interval=1s`, `spark.history.retainedApplications=50`, `spark.history.fs.cleaner.enabled=false`, default replay threads, the in-memory store, one log per fresh history directory, the UI port bound to loopback, and no persistent cache (a fresh store and fresh `spark.local.dir` per run). Where a log does not load in memory, the run records the failure and the same log is measured again with the disk store (`spark.history.store.path` in a fresh directory per run), reported as a separate configuration. The full configuration and the JVM command line go into every raw result (section 14: "pin Spark and JDK versions, heap, retention, replay threads and store configuration").
- Q: How is the native History Server's memory measured? → A: The JVM's peak resident memory, from the operating system's own accounting of the process (`/usr/bin/time -l` on macOS, `VmHWM` and `/usr/bin/time -v` on Linux, normalised to bytes), with the process started in the foreground so the wrapper measures the JVM itself, plus 250 ms samples of the whole process tree to include child processes (section 14: "include child process memory"). The container figures of the superseded baseline are not comparators.
- Q: Does the published comparison include an existing lightweight parser? → A: Section 14: "Include an existing lightweight parser where it exposes comparable output." The candidate is Sync Computing's `spark_log_parser` (`docs/research/existing-tools.md`), run from a pinned release in an isolated environment as a non-claim reference arm, only for the totals its output exposes in common with the History Server's answers (job and stage counts and task totals). If its output shares none of the validated fields, the slice records why and excludes it. It is never a Bloodpipe result and supports no claim about Bloodpipe.

#### Utility evaluation (T22 as replaced)

- Q: Which criteria govern the rerun? → A: Two, scored separately and both published. `docs/utility-gate-2.md` criteria 3 to 5 for the `api` arm against the `shs` arm (same tasks, prompt, instances and run count as U0: three runs per task, run *r* on instance (*r* − 1) mod *n*); and the replaced SC-01 and SC-06 verdicts of `eval/AGENT.md` for both Bloodpipe arms against both baselines (ten repetitions on T01 to T11, the second workload counted separately). Runs 1 to 3 of the ten use exactly U0's instances, so criteria 3 to 5 are scored on runs 1 to 3 and the verdicts on runs 1 to 10, with no extra runs.
- Q: Are the `jq` and `shs` arms reused from U0, as U3 did? → A: No. `eval/AGENT.md` requires "the same tasks, prompt, model, temperature, and turn limit" for every arm, and U3 recorded that wall time is not comparable across batches. Every arm runs fresh in the same batch, on one fixed model named in the results, interleaved sequentially: for each task and repetition, the four arms' sessions run one after another in an order that rotates by repetition, so no arm always runs first and no two sessions share the host at once.
- Q: What does each Bloodpipe arm get? → A: The `analyse` arm is `eval/AGENT.md`'s `bloodpipe` arm: `bloodpipe` (every shipped command: `analyse`, `diff`, their `--summary`, `--fields` and `--help`) and `jq`, with the input paths. The `api` arm is U3's arm with the prototype replaced by the real binary behind the same helper shape (`api PATH`), so the only difference from U3 is the program answering. Every arm uses one template, U0's (`proto/agent/setup.py`: `eval/AGENT.md`'s fixed prompt plus U0's fixed rules paragraph), byte for byte apart from the tool section, so `eval/AGENT.md`'s "same prompt" rule holds across all four arms; the `api` tool section is U3's and the `analyse` tool section follows `eval/AGENT.md`'s `bloodpipe` row.
- Q: How does the `api` helper answer several logs, when `bloodpipe api` reads one log per call? → A: U3's helper served a History Server-style directory holding every input of a run (two for T04, T05 and T09), so `/applications` lists them all. Only `bloodpipe serve PATH...` answers such a catalogue from the same engine and byte-identical bodies. **Decided** (E2, as proposed): the helper forwards each GET to `bloodpipe serve` over loopback, started per helper directory before the run (as the `shs` arm starts its server), and a scripted check confirms every helper answer equals `bloodpipe api LOG PATH` for the same log. This makes slice 001c a dependency: it merges before the V07 review and the binary freeze. The rejected alternative was a helper calling `bloodpipe api` per request, which would differ from U3 on paths without an application ID in the two-log tasks.
- Q: How many runs, and at what cost? → A: Ten repetitions on T01 to T14 for four arms (560 runs) plus three on T15 per arm (12), 572 fresh agent sessions. **Decided** (E3): the full count ("about 570 agent sessions" in the brief), because `eval/AGENT.md` fixes ten repetitions for the verdict and fresh baselines in one batch, so SC-01 and SC-06 are decided.
- Q: Which History Server serves the `shs` arm and the scripted `shs` recipes? → A: The native distribution pinned for SHC (same lock, same configuration with a heap large enough for the eval inputs), so the History Server is never penalised by a container's VM anywhere in this slice. The scripted arms of `eval/run.py`, which time each recipe against a History Server, run inside the final idle session (SHC-09), because they are a timed comparison with the History Server.

#### Publication

- Q: What may the README's Performance section say? → A: Only figures produced by `bench/report.py` from the raw results of the final idle-machine session, each stated "on this machine, the History Server took X and Bloodpipe took Y" with the host described and a link to the raw file and the method; the budget verdicts of section 14 per case and variant, including misses; gate 2's criteria 6 and 7 verdicts per cell, including losses; the 5M and 10M outcomes as capability (completed or a documented limit), never as a ratio when the History Server failed; and Linux figures only in a separately headed secondary table with the between-runner spread. It may not say "faster than the History Server" or any general speed-up, compare across hosts, cases, variants or configurations in one sentence, or quote the superseded container baseline as a comparator. A sentence the report script did not produce from raw data is not a performance figure (constitution X; section 14; PUB-06).
- Q: What does a budget miss change? → A: SC-05: "meet the provisional resource budgets in section 14 or narrow performance claims and record the measured limitation before release". A miss is published as a miss, the limitation is recorded in `docs/limitations.md`, and no README sentence claims the budget for that case. A miss of gate 2's criteria 6 or 7 narrows the published claims the same way (`docs/utility-gate-2.md` "Outcomes").
- Q: How is the compatibility matrix kept honest? → A: It is generated by a script from the fixture manifests (`fixtures/spark/*/MANIFEST.json`, `fixtures/corpus.lock.json`), the golden index (`goldens/shs-4.1.4/index.json` and the new 3.5.10 index) and a machine-readable test report of the run that produced it, and each row cites its fixture, its test and that run. A row whose test failed or did not run is printed as untested, never as supported (constitution VIII: a claim "lapses if those tests stop being reproducible"). A CI check fails when the committed matrix differs from the regenerated one.

#### Session 2026-12-31, later: owner decisions on the scope of the published comparison

These supersede the answers above where they differ, and E4 below:

- Q: Which cases are timed and published? → A: Only `n100k`, `n1m` and `hot1m`, every variant (plain, Zstandard, rolling, and `zstd21` for `n100k`), plus the small real captures, for both tools, on macOS and the Linux runners. The 5M and 10M cases are neither timed nor published; section 14's 5M stress row is withdrawn from publication.
- Q: What happens to the 10M shapes? → A: They stay as untimed ceiling checks (SCL-08, task T037): `n10m` and `hot10m` complete or end with a documented `RESOURCE_LIMIT` with scratch under 4 GiB, and `hot10m-over` ends with `RESOURCE_LIMIT`, exit 6 and no scratch left. Their outcomes are test results in `docs/limitations.md`, with ADR 0009's engineering measurements, never performance figures.
- Q: How many repetitions does a cell run? → A: One first run, then at least 5 and at most 10 warm repetitions. From the 5th, the stopping rule of research R53 and [contracts/stopping-rule.md](./contracts/stopping-rule.md) ends a cell early only when its stated statistic (a 95% bootstrap interval, or a 10% margin for peaks) puts every verdict it feeds on one side of its threshold; it is deterministic, committed before the final session, tested on synthetic series, and every cell reports the repetitions used and why it stopped. A cell that never meets it runs 10. As the brief now states (7ed398d), it is a stated 95% rule, not a proof that more repetitions could not change a verdict; a cell whose median is published without a verdict (the disk store, every Linux cell) runs all 10.
- Q: In what order do the compared arms run? → A: As interleaved pairs (owner's instruction, 31 December 2026): for each case and variant, the History Server's memory store and Bloodpipe `api` run first runs first (the History Server's, whose answers are `api`'s reference), then warm pairs whose order alternates, and the stopping rule applies to the pair. Slow drift in host state then reaches both arms alike. Each History Server repetition stays a fresh cold start.
- Q: What about results from other machines? → A: After the first release, a separate community page (research R54), validated by `bench/report.py --check`, never mixed into the headline comparison; the public call is drafted for the owner's approval before anything is posted.

#### Escalated to the owner, and decided

The owner decided all four on 31 December 2026, each as proposed (**"Accepted changes, 31 December 2026 (owner decisions on slice 004, `specs/004-captures-scale-evaluation/`)"** in `docs/brief.md`). Each item states the question, the decision and the rejected alternative:

- **E1 · Linux reference host.** Decision: GitHub-hosted runners, secondary, with three-instance variance and Zstandard-only 5M and 10M cases (see above). **Superseded in part later on 31 December 2026**: no 5M or 10M case runs on Linux; the runners cover `n100k`, `n1m`, `hot1m` and the small real captures, every cell with all 10 warm repetitions. Alternative: a dedicated, pinned Linux x86-64 host; it pins the model and runs every variant, at a cost the owner bears.
- **E2 · The `api` arm's helper.** Decision: backed by `bloodpipe serve`, which adds 001c as a dependency of task T22. Alternative: per-request `bloodpipe api` with application-ID routing, differing from U3 on paths without an application ID in two-log tasks.
- **E3 · Agent run count.** Decision: 572 fresh sessions (ten repetitions, four arms, fresh baselines). Alternative: 180 sessions, scoring gate 2's criteria only and leaving SC-01 and SC-06 undecided.
- **E4 · Length of the final idle session.** The full protocol (one first run and ten warm repetitions) on every case and variant, both arms, including the History Server on the 5M and 10M logs with the disk store (about 15 minutes per History Server repetition at 5M in the superseded baseline, more at 10M), needs the macOS host idle for an estimated 30 to 40 hours, which the harness may split across several idle sessions because every repetition passes the gate on its own. Decision: the full protocol, split as needed. **Superseded later on 31 December 2026** by the owner's decisions on the scope of the published comparison (above): no 5M or 10M timing, and 5 to 10 warm repetitions under a stopping rule; the final session is now estimated at about 8 to 12 hours (research R51). Rejected alternative at the time: the full protocol up to 1M, and one first run plus two warm repetitions at 5M and 10M, published as not the full protocol and supporting no ratio claim (as the superseded baseline did).

## User scenarios and testing *(mandatory)*

### User story 1: reproduce the reference captures and their History Server agreement (priority P1), T19, V09

A maintainer needs to know that the committed Spark captures are not a one-off: the pinned recipe still produces equivalent logs on both Spark versions, and Bloodpipe's answers agree with the History Server of the matching version. Without this, every compatibility row rests on bytes nobody can regenerate.

**Why this priority**: every compatibility claim and every golden depends on it (constitution VIII and IX).

**Independent test**: rerun the capture recipe for both versions, run the structural reproduction check and the V09 reconciliation, and read one report.

**Acceptance scenarios**:

1. **Given** the pinned 3.5.10 and 4.1.4 images, **When** every case is recaptured, **Then** every case passes `scan.py`, its rows and job outcomes equal the committed capture's, and its rolling cases meet their segment minimums.
2. **Given** every FX1 capture of both versions, **When** the V09 reconciliation runs, **Then** `analyse`'s comparable fields equal the matching-version History Server's, and every other difference has a written reason.
3. **Given** the level-21 Zstandard capture, **When** `analyse` and `api` read it, **Then** each answers within its ceilings and its peak RSS is recorded against ADR 0003's estimate.

---

### User story 2: measure the scale suite against section 14's budgets (priority P1), T20, V11, SC-05

A prospective user reads the README to decide whether Bloodpipe handles their 1-million-task logs on a laptop. The figures they see must come from the section 14 protocol on a named machine, with raw data, and must say plainly where a budget was missed.

**Why this priority**: SC-05 is a release condition and REL1 waits for it.

**Independent test**: generate each case, run the harness's `bloodpipe` arm in both modes, and read the budget table produced from raw results.

**Acceptance scenarios**:

1. **Given** the 100k, 1M and hot 1M cases in plain, Zstandard and rolling variants (and `zstd21` for 100k), **When** the harness runs `analyse` with one first run and 5 to 10 warm repetitions under the stopping rule after validation, **Then** each cell reports median, range, peak RSS, scratch high-water mark, throughput and exit status, and a pass or miss against its section 14 budget.
2. **Given** the 10M and hot 10M cases in the untimed ceiling check, **When** `analyse` and `api` run once, **Then** each completes, or ends with a documented `RESOURCE_LIMIT`, exit 6, with no crash, its scratch high-water mark stays under 4 GiB, and the outcome is recorded as a test result, never as a timing.
3. **Given** the case one task end over the ceiling, **When** `analyse` runs, **Then** it ends with `RESOURCE_LIMIT`, exit 6, and leaves no scratch behind.
4. **Given** any timed cell, **When** it finishes, **Then** it reports how many warm repetitions it ran (5 to 10) and why it stopped.

---

### User story 3: compare with the History Server on the same machine, natively, at the end (priority P1), gate 2 criteria 6 and 7

The owner wants to know whether `bloodpipe api` answers the History Server's question in a tenth of the time and a quarter of the memory, measured fairly: the History Server natively on the same host and disk, nothing else running, every repetition checked for load.

**Why this priority**: gate 2's resource criteria are the measurable reason for the History Server direction, and the accepted change of 31 December 2026 fixes how they are measured.

**Independent test**: with the native distribution installed from its lock, start the unattended final session on an idle machine and read the comparison table, each cell stated "on this machine".

**Acceptance scenarios**:

1. **Given** an idle machine and the pinned native History Server, **When** the final session runs, **Then** every repetition records its one-minute load first, any repetition above 1.0 is rejected and retried, and no figure from a rejected repetition appears in any table.
2. **Given** a container runtime, a build or an agent session running, **When** the final session is started, **Then** the preflight refuses to start and names what is running.
3. **Given** each case and variant, **When** both arms have run, **Then** the table states, for the first answer (Q04) and peak memory, "on this machine, the History Server took X and Bloodpipe took Y", with the ratio and the criterion 6 or 7 verdict, and the History Server's own figures (listed, first answer, all ten answers, warm retrieval).
4. **Given** a log the History Server cannot load in memory, **When** the run fails, **Then** the failure is published, the disk-store figures appear as a separate configuration, and no ratio is claimed from the failure.

---

### User story 4: see which inputs are tested, the limits and how to build (priority P1), T21, V10

An engineer with a Databricks export, an EMR log or a Spark 3.5 rolling directory needs to know before installing whether it has been tested, what Bloodpipe will refuse, and how to build it from source.

**Why this priority**: section 16 makes every compatibility claim conditional on tests, and the release checklist needs the matrix, limitations and build instructions.

**Independent test**: regenerate the matrix from manifests, goldens and a test report, and check that every row cites a fixture and a passing test.

**Acceptance scenarios**:

1. **Given** the committed fixtures, goldens and a test report, **When** the matrix is generated, **Then** it lists each Spark version, layout, codec, vendor family and archive form with its fixture, test and result, for `analyse`, `diff` and `api`.
2. **Given** a test for one row fails, **When** the matrix is regenerated, **Then** that row reads untested and the CI check fails against the committed matrix.
3. **Given** a clean macOS arm64 or Linux x86-64 machine, **When** a reader follows the build instructions, **Then** they obtain a binary that passes `bloodpipe --version` and the offline test suite.

---

### User story 5: learn whether the real binary helps an agent (priority P1), T22 as replaced, SC-01, SC-06

The owner wants the utility evaluation rerun with the real binary: does an agent answer the U1 tasks at least as correctly, more cheaply and without fabrication, through `bloodpipe api` and through `bloodpipe analyse`, than through `jq` or the History Server?

**Why this priority**: the replaced SC-01 and SC-06 are product acceptance criteria; U3 measured only the prototype.

**Independent test**: run the planned sessions, score them with the frozen ground truth, and read the published results file.

**Acceptance scenarios**:

1. **Given** the frozen ground truth and its input digests, **When** the evaluation starts, **Then** any input or task file whose digest differs stops it.
2. **Given** the runs, **When** they are scored, **Then** gate 2's criteria 3 to 5 are reported for `api` against `shs` on runs 1 to 3, and SC-01 and SC-06 verdicts for each Bloodpipe arm against each baseline on runs 1 to 10, with every task and every loss shown.
3. **Given** candidate C (T04 on `sleep`), **When** any Bloodpipe arm answers, **Then** no answer attributes the extra time to a stage (V13).

---

### User story 6: Linux x86-64 secondary figures (priority P3), brief section 14 reference hosts

A Linux user wants figures from their platform, clearly marked as secondary and with their variance shown.

**Why this priority**: the owner's decisions on slice 004 (E1, recorded in the brief's accepted changes) make Linux figures secondary; section 14 still names a Linux reference host. The story is deferrable: the macOS comparison never waits for it.

**Independent test**: dispatch the Linux workflow three times on separate days and read the secondary table with its spread.

**Acceptance scenarios**:

1. **Given** three runner instances, **When** each runs the Linux suite, **Then** each raw result records the runner's CPU model and load, and the published table shows per-runner medians and the between-runner spread.

### Edge cases

- The History Server lists an application but returns 500 on Q04 (out of heap): the run is a failure, recorded with its log tail, and the arm stops for that configuration.
- An answer differs from the reference (wrong stage count, a different body after the allowed normalisations): the run fails validation, is kept in the raw results with its errors, and is excluded from every summary; if the first run fails, the arm stops.
- The load stays above 1.0 for longer than the retry bound: the cell is reported incomplete with its rejections, never filled from a loaded repetition.
- A run's scratch directory is not empty after exit: the leftover is recorded and the run is reported with it (section 13).
- The disk fills while generating a 10M case for the ceiling check: the generator refuses before writing (its free-space guard) or stops with an error before writing a manifest, and no partial case is run.
- A cell's warm repetitions straddle a threshold: the stopping rule never decides, and the cell runs all 10.
- The disk fills while the History Server writes its disk store: the run fails, is kept with its reason, and the free-space check before each disk-store run (sized from the rehearsal's measured store size) makes this a refusal before start rather than a failure mid-run.
- A generated case's decoded digest differs from its manifest after regeneration: the case is refused.
- The native History Server's archive or JDK digest differs from the lock: installation stops before extraction.
- A JVM other than the measured History Server starts during the final session: the next repetition's preflight rejects it.
- An agent session exceeds 20 tool calls or ends without a parseable answer: it scores as incorrect.
- A ground-truth error found during the evaluation: the task is voided for every arm alike with its reason, never corrected for one arm (`eval/AGENT.md`).
- A compatibility row whose fixture is local-only (fetched or generated, not committed): the row rests on a committed, reviewed local test report from the macOS reference host, is marked `local`, names the command that reproduces the fixture, and reads untested once a product source changes after that report's commit.
- A macOS update between rehearsal and the final session: the host record changes, and every published figure comes from the final session alone.
- A macOS update during a final session that spans several idle sessions: `bench/final.sh` checks the host match before every repetition and stops on a mismatch; the owner re-pins the host record and restarts the whole final session, because published tables must come from one host record. The owner turns off automatic updates before the session.

## Requirements *(mandatory)*

### Functional requirements

#### Reference captures and V09 (T19)

- **REF-01**: Every FX1 case of both pinned images MUST be recaptured with the committed recipe, and a reproduction check MUST compare each recapture with the committed capture on: `expected/results.json` rows; job outcomes per job group; the event-type multiset for the types the workload fixes; segment count against the case minimum; Spark's decoded digest against the scan decoder's; and `scan.py`. Byte identity MUST NOT be required.
- **REF-02**: A History Server 3.5.10 golden set MUST be captured from the pinned 3.5.10 image, for every 3.5.10 FX1 capture and the 3.5.10 eval case, for the endpoints the V09 reconciliation reads, with the provenance and committability rules of `goldens/README.md`.
- **REF-03**: A V09 reconciliation MUST compare, for every FX1 capture and eval case of both versions, `analyse`'s comparable fields (Clarifications) with the matching-version History Server's goldens, and write a reconciliation file listing each difference with a semantic reason or marking the input's claim blocked.
- **REF-04**: `api` MUST be checked against the 4.1.4 goldens for every committed and local input with `goldens/check.py`, and the result (exact, normalised, differing and refused counts per input) MUST feed the compatibility matrix.
- **REF-05**: A pinned 4.1.4 Zstandard capture at level 21 MUST be generated, its peak RSS under `analyse` and `api` measured, and the figure recorded against ADR 0003's estimate; a decision MUST be recorded before release if it breaks a budget.
- **REF-06**: The Databricks and EMR samples (V10) MUST be rerun through `analyse` and `api` with their approved order manifests and reference-reducer assertions, and their results MUST feed the matrix.
- **REF-07**: A defect found by REF-01 to REF-06 MUST be fixed in the owning module with a regression test that fails before the fix.
- **REF-08**: Recaptures and the 3.5.10 History Server MUST run in pinned containers with no network, as FX1 and the goldens did; they are fixture tooling, not the published comparison.

#### Scale suite (T20, V11)

- **SCL-01**: The generator MUST add, for the untimed ceiling checks, `n10m`, `hot10m` and `hot10m-over` with exactly 10,000,000, 10,000,000 and 10,000,001 task ends (and as many task starts), checked by the generator before the manifest is written, and MUST verify the decoded size is below 64 GiB.
- **SCL-02**: Each timed case (`n100k`, `n1m`, `hot1m`) MUST be generated on macOS in plain, Zstandard and rolling variants, `n100k` adding a level-21 Zstandard variant (`zstd21`); `hot10m-over` is plain only; each one variant at a time, and deleted after measurement, keeping its manifest; the generator MUST refuse to start when free space is below the size of the variant being generated plus 10%.
- **SCL-03**: The harness's `bloodpipe` arm MUST time `analyse PATH --json` and, separately, `api` for Q01 to Q10, with one first run and 5 to 10 warm repetitions per timed case and variant under the stopping rule of [contracts/stopping-rule.md](./contracts/stopping-rule.md), validated before any timing is accepted.
- **SCL-04**: Each `analyse` result MUST be validated against the generator's expected counts (status complete, task outcomes, speculative and job counts) and each `api` answer against the History Server's validated answer for the same log and query.
- **SCL-05**: Each cell MUST report the first run, median and range of its warm repetitions, how many it ran and why it stopped, peak RSS in bytes, scratch high-water mark, throughput (decoded bytes and attempts per second), exit status, and leftovers.
- **SCL-06**: Every committed real capture under 5 MiB decoded MUST be measured with `analyse`, and the 500 ms median budget judged per capture.
- **SCL-07**: Each published budget row of section 14 (`n100k`, `n1m`, `hot1m`, the small real captures) MUST be judged pass or miss per case and variant from the medians and peaks, by the report script; the 5M row is withdrawn from publication.
- **SCL-08**: In an untimed ceiling check, never published as performance, the 10M and hot 10M cases MUST complete or end with a documented `RESOURCE_LIMIT`; `hot10m-over` MUST end with `RESOURCE_LIMIT`, exit 6, no partial report and no scratch left; scratch high-water marks MUST be compared with 001a's and 003's recorded figures and a decision recorded against ADR 0004 if any exceeds 4 GiB.
- **SCL-09**: `diff` peak RSS MUST be measured per pair of 100k and 1M cases, with 5 to 10 warm repetitions under the stopping rule, and judged against slice 003's SO-23 rule.
- **SCL-10**: The binary measured MUST be the release-mode build from the pinned toolchain, with its build command, optimisation flags, linked libraries and SHA-256 recorded in each raw result.

#### Reference hosts and the idle gate

- **HST-01**: Every raw result MUST record the host facts of section 14: CPU model and core counts, memory, OS and build, compiler and flags, native libraries, storage type and file system, free space, cache state, power source and low-power mode, the load average, and the running-process census of HST-03.
- **HST-02**: Before each repetition, the harness MUST record the one-minute load average and reject the repetition if it is above 1.0, then wait and retry up to a bounded count; every rejection MUST be recorded with its load and time.
- **HST-03**: Before a session and before each repetition, a preflight MUST refuse to proceed while a container runtime or its VM, a `blood` process, a Java process other than the one under test, or an agent session is running, and name what it found by process name only.
- **HST-04**: A cell that cannot collect its repetitions within the retry bound MUST be reported incomplete with its rejections, and MUST NOT be filled from a rejected repetition.
- **HST-05**: The final session MUST run as one unattended script started by the owner, with a dry-run mode that checks every precondition and the lock without measuring.
- **HST-06**: The macOS reference host MUST be pinned by model identifier, chip, core counts, memory, storage and OS build in a committed host record before the final session.
- **HST-07**: The Linux secondary figures, labelled as not from pinned hardware, MUST come from a manual-dispatch workflow on GitHub-hosted `ubuntu-24.04` runners (E1), run on three instances on separate days, each recording its CPU model, with the same idle gate inside the runner, for the timed cases only (`n100k`, `n1m`, `hot1m`) and the small real captures.
- **HST-08**: Every published cell MUST name its host record, and no claim MUST combine hosts.

#### Native History Server comparison (gate 2 criteria 6 and 7)

- **SHC-01**: An opt-in fetch script MUST download the Apache Spark 4.1.4 binary distribution and Temurin 21.0.12.1 for the host platform, verify the Spark archive's SHA-512 and signature against the Apache `KEYS` file and the JDK's SHA-256, compare them with a committed lock file, and refuse to extract on any mismatch.
- **SHC-02**: The harness's History Server arm MUST gain a native mode that runs `HistoryServer` in the foreground from the locked distribution and JDK with the pinned configuration (Clarifications), a fresh history directory, store and local directory per run, bound to loopback, and records the full configuration and JVM command line.
- **SHC-03**: The History Server and Bloodpipe MUST read the same staged file on the same disk: the log is staged (untimed) once per case and variant by hard link into a fresh directory on the volume that holds the generated case, so no copy is made, and both arms read that path.
- **SHC-04**: The native arm MUST measure listed, first answer (Q04) and all ten answers from process launch, and warm retrieval per request over ten passes within each run, by polling over loopback every 50 ms.
- **SHC-05**: The native arm MUST measure the JVM's peak RSS from the operating system's accounting and the process tree's peak from 250 ms samples, normalised to bytes.
- **SHC-06**: A run whose answers fail validation or whose server fails (HTTP 500, out of heap, exit) MUST be kept with its log tail and excluded from summaries; an in-memory failure MUST be followed by the disk-store configuration, reported separately.
- **SHC-07**: Criterion 6 MUST be judged per case and variant as Bloodpipe's `api` Q04 median at most one tenth of the History Server's first-answer median; criterion 7 as Bloodpipe's `api` peak RSS median (the largest over the ten queries per repetition) at most one quarter of the History Server's JVM peak RSS median, both from full-protocol cells only (one first run and 5 to 10 warm repetitions under the stopping rule; the History Server memory cell and the `api` cell run as one interleaved pair, first runs first and then warm pairs in alternating order, and stop together; [contracts/stopping-rule.md](./contracts/stopping-rule.md)).
- **SHC-08**: The non-claim lightweight-parser arm MUST be run or its exclusion recorded with the reason (Clarifications).
- **SHC-09**: The final session MUST be the slice's last measuring work: it runs after every other task, including the evaluation and all rehearsals, and comprises, for the timed cases only, the macOS Bloodpipe budgets, the native History Server arm, the Bloodpipe `api` and `analyse` arms, the lightweight-parser arm and the scripted `eval/run.py` arms, all under the idle gate.
- **SHC-10**: The container baseline MUST stay in `bench/results/shs-baseline.md`, marked superseded with a link to the native results, and MUST NOT be used as a comparator.

#### Publication (T21)

- **PUB-01**: `docs/compatibility.md` MUST be generated by a script from fixture manifests, the corpus lock, both golden indexes and a machine-readable test report, listing per row: input kind (Spark version, layout, codec, vendor family, archive form), command (`analyse`, `diff`, `api`, `serve`), fixture with its digest, test, result and the run that produced it.
- **PUB-02**: A row whose test failed or did not run MUST read untested; inputs the brief or a spec excludes MUST be listed as unsupported with the refusal code users see.
- **PUB-03**: A CI check MUST regenerate the matrix offline and fail when it differs from the committed file.
- **PUB-04**: `docs/limitations.md` MUST list, with sources: unsupported codecs, layouts and vendors and their refusal codes; known partial cases (compaction, gaps, truncation, excluded events, legacy attempt IDs); `api`'s documented differences (`docs/shs-compatibility.md` normalisations) and inputs the History Server cannot load; resource ceilings and the outcomes of the untimed ceiling checks (never as performance figures); every budget or criterion miss; and the evaluation's losses.
- **PUB-05**: `docs/build.md` MUST give build-from-source instructions for macOS arm64 and Linux x86-64 with the pinned toolchain, the locked packages, the native dependency notices, the build command and flags, and the offline test command, and MUST be walked through by CI on both platforms.
- **PUB-06**: The README's Performance section MUST contain only report-script output from the final session's raw data (plus the secondary Linux table), phrased "on this machine, the History Server took X and Bloodpipe took Y", with links to the raw files, the host record and the method, and the misses; it MUST NOT state a general speed-up or quote the superseded baseline as a comparator.
- **PUB-07**: Every published table MUST be produced by `bench/report.py` or the evaluation's scorer from committed raw results; every raw result behind a table MUST be committed under `bench/results/raw/` or `eval/results/`.
- **PUB-08**: The README's status, compatibility and evaluation summaries MUST link to `docs/compatibility.md`, `docs/limitations.md` and the evaluation results file.
- **PUB-09**: Raw results and published files MUST pass the public-repository review: no host names, user names, home paths or other host-identifying values beyond the hardware and OS facts of HST-01.
- **PUB-10**: After the first release, a community results page MUST publish results from other machines only through `bench/report.py --community` with `--check`, grouped by host, never mixed into the README block or `bench/results/native.md`; the public call MUST be drafted for the owner's approval before it is posted (research R54).

#### Utility evaluation (T22 as replaced)

- **EVL-01**: The evaluation MUST refuse to run when any input or `eval/tasks.json` digest differs from `eval/ground-truth.frozen.json`.
- **EVL-02**: Four arms MUST run: `jq`, `shs` (native History Server), `api` (the real binary behind U3's helper shape) and `analyse` (`eval/AGENT.md`'s `bloodpipe` arm with the real binary), each fresh, in one batch on one fixed model, interleaved sequentially per task and repetition in a rotating arm order.
- **EVL-03**: Every arm's prompt MUST come from U0's template (`proto/agent/setup.py`), and the four arms' prompts MUST be byte-identical outside the tool section; they MUST be committed before any run.
- **EVL-04**: Runs MUST follow the instance rule (run *r* uses instance (*r* − 1) mod *n*) with ten repetitions on T01 to T14 and three on T15 (E3), a limit of 20 tool calls, and inputs at opaque read-only paths.
- **EVL-05**: Measurement MUST read the session store read-only and record per run: correctness, fabrication, tool calls, turns, tool output bytes, estimated tokens, billed input and session wall time; and, for the `shs` arm, each History Server's cold start (launch to listed and replayed), reported separately from session wall time as `eval/AGENT.md` asks.
- **EVL-06**: Gate 2's criteria 3 to 5 MUST be scored for `api` against `shs` on runs 1 to 3 of T01 to T11, with T15 void and fabrications counted over T01 to T14.
- **EVL-07**: SC-01's verdict MUST be scored per Bloodpipe arm against each baseline over T01 to T11, ten repetitions: correctness at least the better baseline's (a difference within one instance counts as equal), and lower medians of tool calls, session wall time and billed input tokens; session wall time MUST be labelled as such and not as a measurement of any tool.
- **EVL-08**: SC-06's verdict MUST be scored the same way on the second workload (the public inputs and the 3.5.10 capture), counted separately.
- **EVL-09**: Every run, every task and every loss MUST be published in `eval/results/T22.md` with the per-run table, the per-task table and the criteria table; T12 to T15 are reported and never counted.
- **EVL-10**: A ground-truth error found during the evaluation MUST void the task for every arm with its reason.
- **EVL-11**: The scripted arms of `eval/run.py` MUST gain the real `bloodpipe` and native History Server arms and run in the final session (SHC-09).
- **EVL-12**: The evaluation's outcome MUST be reported against `docs/utility-gate-2.md` "Outcomes": an agent-criteria failure is reported for the owner to decide, never tuned and rerun without an accepted change.

#### V07 review

- **SEC-01**: A V07 coverage table MUST list, for each command (`analyse`, `diff`, `api`, `serve`) and each input form (plain, each codec, rolling, Databricks, EMR, ZIP), the tests for fake secrets and ANSI controls in every untrusted text field, disk full, symlink change and interrupt, naming the test or the gap.
- **SEC-02**: Each gap MUST be closed with a test that fails before any fix it needs, in the owning module.

### Key entities

- **Reproduction record**: per recaptured case, the checks of REF-01 and their outcomes.
- **Reconciliation**: per input, each comparable field's equality and each other difference with its reason or a blocked claim.
- **Native History Server lock**: the Spark archive's name, URL, SHA-512 and signature key fingerprint; the JDK's vendor, version, platform, URL and SHA-256.
- **Host record**: the pinned facts of a reference host (HST-01, HST-06).
- **Idle gate record**: per repetition, the load, the census and accept or reject.
- **Benchmark run**: one arm, case, variant, configuration and repetition, with its validation and measurements.
- **Cell summary**: first run, median, range and verdicts per arm, case, variant and configuration.
- **Compatibility row**: input kind, command, fixture, test, result and run.
- **Evaluation run**: arm, task, instance, repetition, answer, grade and costs.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SC-01** (as replaced): the published verdict for each Bloodpipe arm on T01 to T11, from ten repetitions, says whether it answers at least as correctly as the better baseline and needs fewer tool calls, less session wall time and fewer billed input tokens than each baseline; the verdict is published whichever way it falls.
- **SC-02**: For every FX1 capture of both versions, `analyse`'s comparable fields equal the matching-version History Server's for 100% of fields or carry a written reason; `api` matches the 4.1.4 goldens with no differing response.
- **SC-03**: The scale suite's validated `analyse` and `api` outputs are byte-identical across all warm repetitions and the first run of each cell.
- **SC-04**: Every truncated, gapped or compacted input in the matrix shows its partial status and reason code, never complete.
- **SC-05**: Every published section 14 budget row (`n100k`, `n1m`, `hot1m`, the small real captures) has a published pass or miss per case and variant from the final session, and every miss appears in `docs/limitations.md` with no contrary README claim.
- **SC-06** (as replaced): the SC-01 verdict is published separately for the second workload.
- **SO-30**: Every FX1 case of both versions reproduces under REF-01.
- **SO-31**: Gate 2's criteria 6 and 7 have a published verdict for every full-protocol case and variant where both arms completed, each cell stated "on this machine, the History Server took X and Bloodpipe took Y".
- **SO-32**: Zero published figures come from a repetition whose one-minute load was above 1.0, or from a session whose preflight found a container runtime, build, test, other JVM or agent running.
- **SO-33**: In the untimed ceiling check, both 10M shapes complete or end with `RESOURCE_LIMIT` with scratch under 4 GiB; `hot10m-over` ends with exit 6; no case crashes; the outcomes are recorded in `docs/limitations.md` as test results, and no timing from them is published.
- **SO-34**: The regenerated compatibility matrix equals the committed one in CI, and 100% of its supported rows cite a passing test.
- **SO-35**: Gate 2's criteria 3 to 5 have a published verdict for the real binary's `api` arm.
- **SO-36**: The build instructions produce a binary that passes the offline suite in CI on macOS arm64 and Linux x86-64.
- **SO-37**: Every V07 cell has a named test.
- **SO-38**: Every published cell's stopping record states its warm repetitions (5 to 10) and the reason, and every early stop follows the rule fixed in `contracts/stopping-rule.md` before the final session.

## Assumptions

- Slices 001b and 002 merge to `main` before this slice's measuring tasks; 001c merges before the V07 review and the binary freeze (E2).
- The macOS reference host has at least 80 GB free for the untimed 10M ceiling checks one variant at a time (the plain variant of `n10m` is about 64 GB; staging is by hard link; each variant is deleted before the next is generated), and at least 16 GiB of memory. The current host has about 111 GB free.
- The model used for the evaluation is available for the whole batch; if it is withdrawn mid-batch, the batch restarts on one model.
- The pinned Spark 4.1.4 distribution and Temurin 21.0.12.1 remain downloadable from their archives; the lock makes a substitute detectable.
- `eval/ground-truth.frozen.json` and the voiding of T15 under `docs/utility-gate.md`'s accepted correction stand.
