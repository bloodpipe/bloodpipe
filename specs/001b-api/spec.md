# Feature specification: answer the History Server API from a log (slice 001b)

**Feature directory**: `specs/001b-api` (the project works on `main`; no feature branch)

**Created**: 2026-12-30

**Status**: Draft; split out of `specs/001-analyse-plain-log/` on 2026-12-30. Plan, tasks and analyse wait for ADR 0006 (spike SP2, byte-exact History Server JSON).

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 30 December 2026, in particular the History Server API direction (`bloodpipe api` and `bloodpipe serve`), the tool-survey decision on exact task counters, and the owner's split of slice 001; constitution 1.1.0; `docs/shs-compatibility.md` as the endpoint contract.

**Milestone and backlog**: M1; `docs/plan.md` S001, split into 001a (`specs/001-analyse-plain-log/`), 001b (`specs/001b-api/`) and 001c (`specs/001c-serve/`).

**Input**: Moved from the slice 001 specification (US7, API-01 to API-10, SO-07 and the `api` clarifications); the owner's decisions of 30 December 2026: every endpoint including SQL, and `api`'s exit codes.

## Scope

| Kind | In scope |
| --- | --- |
| Stories | US7, `api`. |
| Requirements | API-01 to API-10. |
| Depends on | 001a's shared reading layer (`specs/001-analyse-plain-log/`, RL-01 to RL-03, through `contracts/reading-layer.md`; the detections of 001a's reading layer (RL-02: refusal codes, line kinds and bytes, snapshot facts, replay boundary and reading ceilings), which this feature maps to its own outcomes) and its counter list (CNT-01, `data-model.md`). |
| Acceptance | SO-07, through the differential parity harness `eval/parity/` against the pinned History Server 4.1.4. |
| Used by | 001c (`specs/001c-serve/`), which serves the same answers over HTTP. |

### Permitted exclusions

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| `api` and `serve` on rolling, compressed, directory or multi-file ZIP inputs, although the prototype reads Zstandard and rolling logs. | Slice scope set on 30 December 2026: plain single files and single-file ZIPs. | Slice 002. |
| History Server endpoints `taskTable` and `/metrics/.../prometheus`, and every UI page. | `docs/shs-compatibility.md`, Endpoints; the API accepted change ("the UI pages are out of scope"). | Not planned. |
| Gate 2's resource criteria 6 and 7 (startup and memory against the History Server). | `docs/utility-gate-2.md`, "Resource criteria (Blood build, later)". | Slice 004. |
| `serve`. | Owner's split of 30 December 2026. | 001c. |

## Clarifications

### Session 2026-12-30 (History Server API, after gate U3)

These answers moved here from `specs/001-analyse-plain-log/spec.md` when the slice split; the two escalations are now decided.

Gate U3 passed (`eval/results/U3.md`): the prototype's `api` matched the pinned History Server on 12,281 of 12,281 responses after the documented normalisations, and agents answered at least as well as with the History Server at lower median cost. The brief's accepted change makes `docs/shs-compatibility.md` the contract for `api` and `serve`, and the slice scope set by the owner is `analyse` plus `api` and `serve` for plain single files and single-file ZIPs. These answers come from the brief, constitution 1.1.0, `docs/shs-compatibility.md`, `docs/utility-gate-2.md`, `eval/parity/` and the U3 results. **Escalated** marks a product decision.

- Q: Does `api` follow `analyse`'s record rules? → A: No. `api` replays with Spark 4.1.4's own semantics as `docs/shs-compatibility.md` records them: `JsonProtocol` defaults for missing optional fields (`Stage Attempt ID` 0, `Attempt` 1, an all-zero metrics object for a task end without `Task Metrics`), replay stopping at a missing required field with everything before kept, unknown events skipped, a non-JSON line tolerated only as the last line of an in-progress log, and the listener's write points and orders. `analyse` keeps every rule in this spec unchanged. The two commands share only reading: path checks, sniffing, the ZIP reader, the line reader and the JSON parser.
- Q: Which inputs do `api` and `serve` accept in this slice? → A: A plain single file or a ZIP holding one plain event file, read through 001a's reading layer, with the detections of 001a's reading layer (RL-02: refusal codes, line kinds and bytes, snapshot facts, replay boundary and reading ceilings); everything the layer refuses is refused with the same codes, exit 3. `analyse`'s record rules (IN-04, IN-06, IN-07) do not apply: `api` uses Spark's (API-04). Zstandard, rolling and directory inputs, which the prototype reads, wait for slice 002.
- Q: For a ZIP input, what is the log's file name and modification time? → A: The event member's final name component is the file name (it decides `.inprogress` handling and the `/logs` member name), and the archive file's modification time stands for the log's (N1 and N2 below). The ZIP's own stored member times are never used, because they carry no time zone.
- Q: Which endpoints must `api` answer? → A: Every endpoint marked "Yes" or "Yes, as the same error" in `docs/shs-compatibility.md`, with every documented query parameter, field derivation, order and error text, including SQL executions, environment, executors, storage, `/logs`, thread dumps and streaming; `taskTable` and the Prometheus endpoint are not served. That file is the contract the brief names. Decided by the owner on 30 December 2026: every endpoint, SQL included, in this feature.
- Q: What does Bloodpipe put where the History Server uses its own clock or file system (N1, N2)? → A: `lastUpdated` and `lastUpdatedEpoch` are the input file's (or ZIP archive's) modification time in milliseconds, and "now" for a running task, SQL execution or driver duration in an incomplete log is the same time. Every answer is then repeatable and independent of when it is asked, as `docs/shs-compatibility.md` states.
- Q: What exactly does `bloodpipe api` print, and with which exit code? → A: The response body, byte for byte, on stdout, followed by LF unless the body is a `/logs` ZIP; nothing on stderr unless Bloodpipe itself refuses the input. Exit 0 for a 2xx status; 2 for 400 and 404, because the request names something that is absent or malformed and the caller must fix it (brief section 5, "fix command"); 3 for 500 and 503, because the answer is not available from this log (brief section 5, "obtain a supported export"). The prototype exited 1 for every non-200 status, which section 5 reserves for internal failures. Decided by the owner on 30 December 2026.
- Q: How is ENDPOINT written? → A: As the path after `/api/v1`, starting with `/` (`/applications`), with an optional query string; a leading `/api/v1` is also accepted. Anything else is a usage error, exit 2, before the log is read.
- Q: What happens to a log the History Server cannot load? → A: A log it never lists (for example an application start without `User`) is refused with exit 3 and the new code `HISTORY_SERVER_CANNOT_LOAD`, whose message names the missing field from a fixed list and never a value, and no body is printed, as the prototype did and U3 counted as correct. A log it lists but cannot build answers status 500 with a plain-text explanation, the documented normalisation N4, and exit 3.
- Q: Do `api` and `serve` keep section 13's privacy rules? → A: No, by the accepted change and constitution 1.1.0, principle II, which scopes the exclusions to `analyse`, `diff`, `check` and `tui`: they return what the History Server returns, including application names, hosts, properties and SQL text, redacted with Spark's default `spark.redaction.regex`. Bloodpipe's own messages on stderr still name no path or value.
- Q: Do section 13's ceilings apply to `api` and `serve`? → A: Yes (constitution 1.1.0, principle V). A ceiling reached gives `RESOURCE_LIMIT`, exit 6, with no partial body. Where a ceiling makes Bloodpipe refuse a log the History Server would load (for example a line above 16 MiB), that is a documented difference, now recorded in `docs/shs-compatibility.md` ("Differences from Bloodpipe's resource ceilings"), and the parity harness reports it separately, never as a match or a difference; the History Server's retention defaults (1,000 jobs, 1,000 stages, 100,000 tasks per stage, 100 dead executors, 1,000 SQL executions) apply as output semantics.
- Q: Where do this feature's expected outputs come from? → A: From the pinned History Server 4.1.4 through `eval/parity/` (`docs/utility-gate-2.md`, honesty rules; constitution IX); never from the prototype in `proto/`, which is a behavioural reference only, and never from Bloodpipe.

## User scenarios and testing *(mandatory)*

### User story 7: answer the History Server API from a log (priority P1), added by the accepted change of 30 December 2026

A coding agent or engineer asks `bloodpipe api PATH ENDPOINT` for any History Server `/api/v1` read endpoint and gets exactly the JSON the pinned Spark History Server 4.1.4 would return for that log, with no Java and no server.

**Why this priority**: Gate U3 showed agents answer at lowest cost through this API, which they already know. It is now the slice's main agent interface.

**Independent test**: Run the parity harness (`eval/parity/`) against the built binary on every slice-001 input and compare each response with the History Server's capture.

**Acceptance scenarios**:

1. **Given** the FX1 Spark 4.1.4 `plain` capture, **When** I run `bloodpipe api PATH /applications`, **Then** stdout is the History Server's body for the same log, byte for byte after normalisation N1, followed by LF, and the exit code is 0.
2. **Given** any slice-001 input of the parity corpus, **When** the harness sends every request it derives (application list filters, jobs, stages with every variant, task summaries and lists, executors, storage, environment, SQL, `/logs`, thread dumps, streaming and error cases), **Then** every status and body equals the History Server's after only normalisations N1 to N5, and none differs.
3. **Given** a request for a job that does not exist, **When** I run `api`, **Then** stdout is `unknown job: 7` and LF, and the exit code is 2.
4. **Given** a ZIP holding the same log, **When** I run any request, **Then** the answer equals the plain file's, except `lastUpdated`, which follows the archive's modification time, and `/logs` returns a ZIP whose member is the event member with identical bytes.
5. **Given** a log whose application start lacks `User`, **When** I run `api`, **Then** nothing is printed on stdout, stderr names the missing field, and the exit code is 3 (`HISTORY_SERVER_CANNOT_LOAD`).
6. **Given** a task end without `Task Metrics`, **When** I ask for its stage's tasks, **Then** the task shows Spark's all-zero metrics, as the History Server does, while `analyse` on the same log counts it in `unmeasured_attempts`.
7. **Given** a task whose `Executor CPU Time` in nanoseconds is above 2^53, **When** I ask for its stage, **Then** the value appears exactly as the History Server writes it.
8. **Given** the same request run twice, under different time zones and locales, **When** I compare the outputs, **Then** they are byte-identical.

### Edge cases

- `api` and `analyse` disagree by design where Spark's replay and this spec's record rules differ (for example a task end without `Task Metrics`, or a missing `Stage Attempt ID` in a log where others carry it); each follows its own contract.
- A log named `*.json` is read by `api`; the History Server would misread the suffix as a codec, so the parity harness renames such inputs, as U0 and U3 did.
- A `/logs` request on a ZIP input returns a ZIP built as the History Server builds one for a single file, whose member name is the event member's final name component.

## Requirements *(mandatory)*

### Functional requirements

- **API-01**: `bloodpipe api [--] PATH ENDPOINT` MUST take exactly one PATH and one ENDPOINT, where ENDPOINT is a path after `/api/v1` starting with `/`, optionally with a query string, or the same path with a leading `/api/v1`; anything else MUST exit 2 before the log is read. `bloodpipe api --help` MUST describe it and point to `docs/shs-compatibility.md`.
- **API-02**: PATH MUST be a plain single file or a ZIP holding one plain event file, read through 001a's reading layer with the detections of 001a's reading layer (RL-02: refusal codes, line kinds and bytes, snapshot facts, replay boundary and reading ceilings); every input the layer refuses MUST be refused with the layer's code, exit 3, and every other detection MUST be mapped to an outcome by API-04, API-06 and API-09.
- **API-03**: For every endpoint marked "Yes" or "Yes, as the same error" in `docs/shs-compatibility.md`, the status and body MUST equal, byte for byte, what the pinned Spark History Server 4.1.4 with the default settings listed there returns for the same log and request, after only normalisations N1 to N5; field derivations, write points, orders and error texts MUST follow that file.
- **API-04**: `api` MUST replay with Spark 4.1.4's `JsonProtocol` and listener semantics as `docs/shs-compatibility.md` records them, independently of `analyse`'s record classification, which MUST NOT change.
- **API-05**: Where the History Server uses its clock or file system (N1, N2), `api` MUST use the input file's, or the ZIP archive's, modification time in milliseconds, so that every answer is repeatable and independent of time zone and locale.
- **API-06**: A log the History Server never lists MUST be refused with `HISTORY_SERVER_CANNOT_LOAD`, exit 3, naming the missing field and printing no body; a log it lists but cannot build MUST answer 500 with a plain-text explanation (N4) and exit 3.
- **API-07**: `api` MUST print the body byte for byte on stdout, followed by LF unless the body is a `/logs` ZIP, and exit 0 for 2xx, 2 for 400 and 404, and 3 for 500 and 503.
- **API-08**: `api` and `serve` MUST return what the History Server returns, including application names, hosts, properties and SQL text, redacted with Spark's default `spark.redaction.regex`; Bloodpipe's own stderr messages MUST still name no path or value (constitution 1.1.0, principle II).
- **API-09**: Section 13's ceilings MUST apply to `api` and `serve`; reaching one MUST give `RESOURCE_LIMIT`, exit 6, with no partial body. The History Server's retention defaults MUST apply as output semantics.
- **API-10**: For a ZIP input, the event member's final name component MUST stand for the log's file name, and the archive's modification time for the log's.

### Key entities *(include if feature involves data)*

- **History Server answer**: one `/api/v1` response (status, media type, body) for one log and request, as `docs/shs-compatibility.md` defines it.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SO-07**: On the parity harness's `eval` corpus restricted to slice-001 inputs (every plain single-file input, and a single-file ZIP of each), every response of `bloodpipe api` equals the pinned History Server's after only normalisations N1 to N5, none differs, at least 95% are byte-identical without normalisation, and every input the History Server cannot load is refused with a named cause; the `apache` corpus is reported separately as extra coverage.

## Assumptions

- ADR 0006 (spike SP2, byte-exact History Server JSON: Java double formatting, escaping, dates, ordering, streaming) decides how the JSON is produced; the plan waits for it.
- The parity harness `eval/parity/` and its pinned History Server container are the acceptance oracle; captures contain log content and are never committed.
- 001a's reading layer is unchanged by this feature.
