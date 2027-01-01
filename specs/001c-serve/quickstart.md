# Quickstart: validate `serve` (slice 001c)

This guide runs `serve` and the checks that prove it. The contracts are [contracts/cli.md](./contracts/cli.md) and [contracts/http.md](./contracts/http.md); ceilings are in [data-model.md](./data-model.md#ceilings).

## Prerequisites

- Blood 0.0.26 from `BLOOD_VERSION`, and Python 3.14 or later for the harness (`goldens/check.py` needs `compression.zstd`; `tests/setup.sh` installs the rest).
- A git checkout, not an exported tree: the policy suites list the sources with `git ls-files`.
- 001a, 001b and slice 002 on `main`, so that `bloodpipe api` answers every input form.
- For the supplementary captures (`tests/serve/capture_extra.py`, run once and committed) and the scheduled golden: Docker with FX1's pinned 4.1.4 image.
- The test-only hook program: `blood build bloodpipe.testhooks.main -o tests/.out/bloodpipe-hooks` (never part of a release; `tests/run.py` builds it first).

## Build and run

```sh
blood build
./bloodpipe serve fixtures/spark/4.1.4/plain/events/local-1798569272368
# stderr: bloodpipe: serving http://127.0.0.1:18080/api/v1
#         bloodpipe: serving http://[::1]:18080/api/v1
curl -s http://127.0.0.1:18080/api/v1/applications
```

Stop it with Ctrl-C (exit 130) or `kill -TERM` (exit 143).

## Validation scenarios

The table lists each scenario, its command and the expected outcome:

| Scenario | Command | Expected |
| --- | --- | --- |
| Unit tests. | `blood test` | Every `serve/*_tests.blood` passes. |
| Every pull-request suite. | `python3 -I tests/run.py` | Builds the hook program, then runs every suite, `SERVE_SUITES` last: every `tests/serve/` suite below except the scheduled one. |
| Slice 002's inputs. | `python3 -I tests/serve/test_sets.py` | A rolling directory and a plain file listed together; unlisted sets left out with the note; a symbolic link refused; every listed `fx1-*` and `set-*` golden answered as captured. |
| Refused binds. | `python3 -I tests/serve/test_bind.py` | `0.0.0.0`, `::`, `192.168.1.10` and `::ffff:127.0.0.1` exit 2 with `NON_LOOPBACK_BIND`; `localhost` exits 2 with `USAGE`; nothing listens. |
| Parity with the History Server. | `python3 -I tests/serve/test_parity.py` | For every committed slice-001 golden input and request, sent with the goldens' request headers: status, headers in order (except `Date`) and body equal after N1 to N6. |
| Wire behaviour. | `python3 -I tests/serve/test_wire.py` | `HEAD`, HTTP/1.0, `Connection`, `POST`, `OPTIONS`, `//`, stray `%`, `%2F` and `+` heads, and the T004 cases, equal `tests/serve/shs/heads.shs.txt` and `extra.shs.txt` apart from `Date` and the documented differences. |
| Ceilings. | `python3 -I tests/serve/test_ceilings.py` | The captured oversized-head answer above 8,192 head bytes; the 129th client waits and is then served; `/version` is answered while 16 slow `Large` answers hold every slot; idle, slow-head and unread connections close after 8 seconds. |
| Signals. | `python3 -I tests/serve/test_signals.py` | 130 and 143, listeners closed at once, an open stream finishes, a stalled client cut at 5 seconds, no scratch left; signals during startup exit before any socket. A signal in the first few milliseconds, before `main` opens its watchers, ends the process by the signal itself (the known limit in [the registry](../001-analyse-plain-log/contracts/registry.md)). |
| Streaming and memory. | `python3 -I tests/serve/test_stream.py` and `python3 -I tests/serve/test_memory.py` | A generated task list of more than 200 MB arrives chunked with the generator's task count, keep-alive holds, memory grows by less than 16 MiB. |
| Offline and sockets. | `sh tests/offline/run.sh` (extended with the `serve` suite) and `python3 -I tests/serve/test_sockets.py` | Suite passes with outbound traffic blocked and a read-only input directory; only loopback sockets exist. |
| Policy. | `python3 -I tests/policy/test_serve_policy.py` | Caps, guards and forbidden operations unchanged. |
| Scheduled: ZIP64 and large bytes. | `python3 -I tests/serve/scheduled.py` (with `--golden DIR` after `tests/serve/capture_extra.py --input LOG --out DIR`) | A `/logs` answer above 4 GiB opens in `zipfile` with ZIP64 records, the member equals the input and memory grows by less than 16 MiB; the large task list equals its local golden; the head parser survives the long fuzz budget. |

## Measurements (untimed)

| Measurement | Command | Recorded in |
| --- | --- | --- |
| The PATH ceiling at its real value, and ADR 0011's worst case at scale. | `nice python3 -I tests/serve/measure_paths.py --warm 2 paths-10000 paths-over sets-100x1000 sets-10x10000` | ADR 0009, ADR 0011. |
| The 1,000,000-file catalogue ceiling at its real value (owner decision O3; it generates 1,000,001 small files, and each load takes about two minutes). | `nice python3 -I tests/serve/measure_paths.py --warm 2 files-max files-over` | ADR 0009, ADR 0011. |
| The handed-over History Server comparison. | `python3 -I fixtures/fetch.py fetch`, `python3 -I tests/serve/capture_extra.py --goldens ID...`, then `python3 -I tests/serve/test_parity.py --no-zip --root goldens/.local/shs-4.1.4 ID...` | `eval/results/001c-parity.md`. |
