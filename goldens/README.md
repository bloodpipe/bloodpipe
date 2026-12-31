# History Server goldens

This directory holds the expected answers for `bloodpipe api` and `bloodpipe serve`: what the pinned Spark History Server 4.1.4 returns for each input log, request by request. Slices 001 and 002 take their `api` test expectations from here.

It also holds a smaller set from the pinned History Server 3.5.10, `shs-3.5.10/`, used only for the V09 reconciliation of the Spark 3.5.10 captures against the History Server of their own version (see [History Server 3.5.10 goldens](#history-server-3510-goldens)). `api` keeps 4.1.4 as its only reference.

## The rule

Goldens come only from the pinned History Server. They are never produced, edited, or "fixed" from Bloodpipe, the U3 prototype (`proto/`), or the reference reducer (`oracle/`). If an implementation disagrees with a golden, either the implementation is wrong or the difference is one of the documented normalisations; a golden changes only by recapturing it from the pinned server.

## Provenance

Every golden was captured as follows:

- **Server:** `apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7` (FX1's image), started as `org.apache.spark.deploy.history.HistoryServer` with `spark.history.fs.logDirectory=file:/logs`, `spark.history.fs.update.interval=1s`, `spark.history.retainedApplications=50` and every other setting at its default, as `docs/shs-compatibility.md` assumes.
- **Container:** one fresh container per input and only one at a time, `--network none`, `--memory 3g` (no swap), two CPUs, `TZ=UTC`, run under `nice`. The only mount is the input's staged log directory, read-only.
- **Staging:** each input is copied alone into `.local/stage/<id>/`, so `/applications` describes only that input. A log named `*.json`, `*.txt` or `*.log` is renamed without that suffix, because the History Server reads the last dot suffix as a codec name and never loads such a log as named (U0 and U3 did the same). Codec suffixes, `.inprogress` and other compression suffixes such as `.gz` are kept, so the server's own answer to them is recorded. `manifest.json` marks every renamed entry.
- **Requests:** the list built by `eval/parity/endpoints.py`, unchanged: the version, the application list with every documented filter, then every job, stage, stage attempt, task summary, task list, executor, RDD, SQL execution and `/logs` endpoint with their documented query parameters, plus the error cases. Requests are made from inside the container with Python's `urllib` (`Accept-Encoding: identity`).

## Inputs

`golden_inputs.py` lists the inputs; `python3 -I goldens/golden_inputs.py` prints them. They are:

- **FX1:** every capture under `fixtures/spark/` for Spark 3.5.10 and 4.1.4 (plain, Zstandard, LZ4, Snappy, LZF, plain and Zstandard rolling, and the three abrupt cases), and `fixtures/generated/3.5.10/plain-rolling`.
- **Local FX1 cases:** `fx1-4.1.4-zstd-l21`, the 4.1.4 Zstandard capture at `spark.io.compression.zstd.level=21` (slice 004 REF-05), from `fixtures/generated/4.1.4/zstd-l21/`. `golden_inputs.LOCAL_CASES` lists it; regenerate it with `fixtures/capture/capture.sh 4.1.4 zstd-l21`. Its goldens are never committed.
- **Eval:** the 20 U1 eval inputs; those that are FX1 or fetched inputs appear as aliases of them.
- **Fetched:** every event log under `fixtures/fetched/` (run `python3 -I fixtures/fetch.py fetch` first), one input per distinct file, plus the attempt sets the History Server merges: `apache-local-1430917381535-attempts` and the two `apache-broken-*` directories. Files that are not event logs (expected REST answers, parsed outputs, macOS metadata, archives whose members are listed separately) are skipped, and `.local/skipped.json` lists them with the reason.
- **Synthetic:** the corner cases of `specs/001b-api/research.md` R17 that no capture holds, as `synthetic-*` inputs: lone surrogates and supplementary characters, terminal controls in an application name, a task end without metrics, values at 2^53 + 1 and above 2^63 - 1, a stage total above 2^63 - 1, number forms (`1.0`, `1e3`, `-0`, `1.5`) where Spark reads integers, an application start without `User` or `App ID`, a truncated `.inprogress` log and the same bytes without the suffix, a SQL plan nested beyond depth 128, and the retention cases (1,001 jobs and stages, 1,001 SQL executions, 100,001 tasks in one stage, 101 dead executors). `synthetic/make_cases.py` writes them deterministically under `.local/synthetic/`, from the committed FX1 4.1.4 plain capture, and `synthetic/cases.json` lists each case's purpose, files and SHA-256. `python3 -I goldens/synthetic/make_cases.py --check` regenerates every case and fails if a byte differs.
- **Set** (slice 002, task T006): the History Server's answers for slice 002's input forms, as `set-*` inputs: from FX1's 4.1.4 `plain-rolling` and `zstd-rolling` captures, a middle gap, an index repeated as `events_02_`, a leading gap, no status file and a directory renamed `before/`; FX2 (`fixtures/spark/4.1.4/zstd-rolling-compacted/`, an alias of its FX1 input) and FX2 with index 1 repeated before its compacted file; the 4.1.4 Zstandard file without its suffix and as `.zst`; a gzip copy of the plain capture; and a Databricks-style rollover set. `tests/api/make_set_cases.py` writes them deterministically under `tests/.out/set-cases/`, and `tests/api/set_cases.json` lists each case's purpose, files and SHA-256. A ZIP of a set has no golden of its own: its directory's golden is the oracle (slice 002 research R15).

Inputs with the same staged names and bytes are captured once, and every other reference becomes an alias in `refs`.

## What may be committed

Goldens for an input are committed only when every input file is tracked by git (FX1's `fixtures/spark/` and `eval/cases/`), or the input is a synthetic or set case whose regenerated bytes equal `synthetic/cases.json` or `tests/api/set_cases.json`, and the stored golden passes `fixtures/capture/scan.py`. Synthetic inputs themselves are not committed: the generator and its FX1 source are, and `golden_inputs.py` and `check.py` regenerate a missing input before use. Everything else goes to the gitignored `.local/shs-4.1.4/`.

Fetched logs stay local even though every fetched source is Apache-2.0: their answers carry host names, user names, application names and SQL from real logs, and `AGENTS.md` forbids committing those while the source's redaction review in `fixtures/corpus.lock.json` is still `not reviewed`. Once a reviewer records an outcome for a source, `golden_inputs.committable()` lets its goldens be committed, provided its licence is in `LICENCES_OK` and the scan passes. `fixtures/generated/` inputs stay local because the input itself is not committed.

`shs-4.1.4/index.json` is committed and lists every input, local or not: its SHA-256, whether the History Server lists it, whether its application data loads, the response count, the normalisations that apply, and, for inputs that do not load, the reason reduced to exception classes so that no log content appears. The index is rebuilt from the golden directories present on the machine; an input it already lists whose golden is absent there (a local golden captured on another machine) keeps its entry.

## Layout

Each input has one directory, `shs-4.1.4/<id>/` or `.local/shs-4.1.4/<id>/`, holding three files:

| File | Contents |
| --- | --- |
| `manifest.json` | Input ID, family, `refs`, origin and licence, input SHA-256 and its scheme, every staged file with its source path, size and SHA-256, the image and digest, server settings, capture time, the load record, response and normalisation counts, the decoded SHA-256 of the bodies file, and the scan result. |
| `responses.jsonl` | One line per request, in request order: `path`, `status`, `headers` (every header the server sent, in order), `normalisations` (the IDs that apply to this response), and `body` (decoded size, decoded SHA-256, and where it is stored). This is the endpoint list. |
| `bodies.bin` | Every distinct body once, concatenated in first-request order; each response gives its `offset`. |

A file over 64 KiB is stored compressed with Zstandard as `<name>.zstd` (level 19), and `manifest.json` names the file actually written. Every SHA-256 is of the decoded bytes.

A `/logs` ZIP whose every member is a staged input file, by name and SHA-256, is stored as its member list only (`"stored": "zip-members"`, with `zip_members`). N5 compares a ZIP by member names and member bytes, and those bytes are the input itself, so `check.py` rebuilds the ZIP from the staged input after checking each member's SHA-256. Any other ZIP is stored whole.

The `Date` header is the server's clock and differs on every capture; `manifest.json` lists it under `volatile_headers`.

## Load record

`manifest.json` has a `load` object, so "loads more" checks can be tested:

- `listed`: the application appears in `/applications`.
- `loaded`: it is listed and `/applications/<id>/jobs` returns 200 for every attempt, meaning the server could build its application data.
- `entries`: for each staged file or directory, the server's listing outcome (`finished` or `failed`) and the errors it logged while listing or replaying, taken from the server's own log.
- `ui`: the status of each attempt's `/jobs`.

## Normalisations

Each response lists the normalisations from `docs/shs-compatibility.md` that apply to it, computed when the golden is written:

- **N1:** `lastUpdated` and `lastUpdatedEpoch` in application and attempt objects.
- **N2:** for incomplete logs only, the "now" values of running tasks, the driver and running SQL executions.
- **N3:** the body of Jersey's own 404 page; the status is still compared.
- **N4:** the body of a 500 error page; the status is still compared.
- **N5:** a `/logs` ZIP, compared by member names and member bytes.
- **N6:** in an application attempt object, `startTimeEpoch`, `endTimeEpoch` and `lastUpdatedEpoch` compare as a set, because the History Server's order for them changes between launches (ADR 0006). A response is marked N6 when the captured order differs from the fixed order Bloodpipe writes (`endTimeEpoch`, `lastUpdatedEpoch`, `startTimeEpoch`).

N1, N2 and N6 are detected with `eval/parity/diff.py`'s own `normalise()`; nothing is re-implemented here. After the normalisations change, run `python3 -I goldens/capture.py --reclassify` to recompute every response's list without recapturing.

## Check an implementation

`check.py` runs any implementation's `api` command for every golden request and compares its output with `eval/parity/diff.py`'s `compare()`, so only the normalisations above are applied:

```sh
python3 -I goldens/check.py --cmd 'bloodpipe api {log} {endpoint}'
python3 -I goldens/check.py --cmd 'python3 proto/bloodpipe_proto.py api {logdir} {endpoint}' --exit-map proto 'fx1-*-plain'
python3 -I goldens/check.py --local --cmd '...'      # also the local goldens
```

The command is split like a shell line and run without a shell. `{log}` is the staged log directory's only entry, `{logdir}` is the directory itself, and `{endpoint}` is the request path. `{log}` is the log file, ZIP or, from slice 002, rolling directory that `bloodpipe api` takes as PATH (`specs/002-rolling-and-compressed/contracts/cli.md`; `api` refuses a Databricks rollover set, SHS-05), so `bloodpipe api` uses `{log}`; the prototype reads directories, so its line uses `{logdir}`. stdout is the body, with one trailing LF dropped unless the body is a ZIP. The exit status stands for the HTTP status through `--exit-map`: `spec001` (the default: 0 for 2xx, 2 for 400 or 404, 3 for 500 or 503, from slice 001's clarification), `proto` (0 for 2xx, 1 otherwise) or an explicit map such as `0=200,2=400/404,3=500/503`.

For an input the History Server does not list, nothing is compared: the check records whether the implementation refuses (a non-zero exit on `/applications`) or answers, so the loads-more criterion can be judged. The report goes to `.local/check-report.json`, and the exit status is 1 if any response differs.

## Regenerate

You need Docker with FX1's 4.1.4 image, and the public corpus fetched by `fixtures/fetch.py` for the fetched inputs. Then run these commands:

```sh
nice python3 -I goldens/capture.py                      # every input
nice python3 -I goldens/capture.py 'fx1-4.1.4-*'        # by ID or glob
nice python3 -I goldens/capture.py --family fetched --skip-done
python3 -I goldens/capture.py --index-only              # rebuild index.json only
```

To capture the History Server 3.5.10 goldens, run this command:

```sh
nice python3 -I goldens/capture.py --image 3.5.10       # every 3.5.10 input
```

`capture.py` waits for any other Spark container to finish before it starts one. A recapture changes `captured_utc`, the `Date` headers and the N1 values, and nothing else unless the server's answers changed. Each committed recapture adds the compressed files to git history again, so recapture only when the pinned server or the request list changes.

## Current corpus

The captures of 30 December 2026 cover 107 inputs and 143,956 responses:

| Family | Inputs | Listed and loaded | Listed, data fails to load | Not listed | Location |
| --- | --- | --- | --- | --- | --- |
| FX1 | 20 | 20 | 0 | 0 | 19 committed; `fixtures/generated/3.5.10/plain-rolling` local. |
| Eval (not already FX1 or fetched) | 12 | 11 | 1 (`eval-derived-cut-mid-line`, HTTP 500) | 0 | Committed. |
| Fetched | 56 | 28 | 0 | 28 | Local. |
| Synthetic | 19 | 16 | 1 (`synthetic-truncated-no-suffix`, HTTP 500) | 2 (`synthetic-no-user`, `synthetic-no-app-id`) | Committed. |
| FX2 and set (31 December 2026) | 16 | 2 (FX2, and FX2 with an index repeated before its compacted file) | 0 | 14 | Committed. |

Of the 14 set inputs the History Server does not list: the rolling sets with a middle gap, a repeated index among the read files, a leading gap (Spark's reader accepts it, but its listing finds no application start, which segment 1 held), no status file or a renamed directory finish listing with no application; the `.gz` and `.zst` files fail with `CODEC_NOT_AVAILABLE`; the Zstandard file without a suffix fails with `MalformedInputException` (read as plain text); and the Databricks-style set is not a Spark log directory.

The 28 fetched inputs the History Server does not list are the 16 SparkDoctor logs (no `User` in the application start event), 7 Databricks rollover parts whose segment holds no application start, and 5 gzip files (`CODEC_NOT_AVAILABLE`). The committed goldens are 50 inputs, 99,442 responses and 12 MiB on disk; the synthetic ones are 42,565 responses, most of them `synthetic-retain-jobs-stages`'s per-stage requests.

## History Server 3.5.10 goldens

`capture.py --image 3.5.10` writes `shs-3.5.10/<id>/`, `.local/shs-3.5.10/<id>/` and `shs-3.5.10/index.json` (slice 004 REF-02; research R45), with the same layout, provenance record, normalisation marks, scan and committability rules as the 4.1.4 set. It differs in three ways:

- **Server:** `apache/spark:3.5.10-scala2.12-java17-python3-ubuntu@sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c`, FX1's 3.5.10 image, with the same settings and container rules as above.
- **Inputs:** only the Spark 3.5.10 inputs: every 3.5.10 FX1 capture under `fixtures/spark/3.5.10/`, `fixtures/generated/3.5.10/plain-rolling` (local), and the eval case `eval-3.5.10-base-35`. The fetched corpus and the synthetic cases are not needed.
- **Requests:** the V09 subset that `tests/golden/test_v09.py` reads, not `eval/parity/endpoints.py`: `/applications`, `/applications/{id}`, and per attempt `/jobs` and bare `/stages` (Spark's default `details=false`). An application whose attempts carry an ID is asked `/applications/{id}/{attempt}/jobs` and `/stages`; one without, `/applications/{id}/jobs` and `/stages`. `manifest.json` records the plan under `endpoints.plan`.

These goldens are V09's reference for the 3.5.10 captures only. They are not an `api` reference: `check.py` reads `shs-4.1.4/` unless told otherwise.

The History Server 3.5.10 captures of 31 December 2026 cover 11 inputs and 44 responses, every one listed and loaded: 10 committed (the nine 3.5.10 FX1 captures under `fixtures/spark/3.5.10/` and `eval-3.5.10-base-35`, 232 KiB) and `fx1-3.5.10-plain-rolling` local. The 4.1.4 set gained the local `fx1-4.1.4-zstd-l21` (5,731 responses, loaded).

## Known limits

The goldens have these limits:

- The request list is `eval/parity/endpoints.py`. An endpoint or parameter it does not ask has no golden.
- `eval/parity/diff.py` treats an N3 page as equal only when the implementation's body is empty, which is stricter than the documented "status compared, body ignored". `check.py` inherits this rather than redefining N3; an implementation that prints a message with a Jersey-style 404 will show as differing until `diff.py` is aligned with the documentation.
