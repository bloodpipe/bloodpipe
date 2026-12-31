# Quickstart: slice 004 validation

This guide shows how to run and check each part of the slice. It links the contracts rather than repeating them. Commands run from the repository root.

## Prerequisites

You need the following:

- A release build of `./bloodpipe` from the pinned toolchain (`docs/build.md` once T052 lands).
- Python 3.14 or later for `bench/`; Docker with FX1's pinned images for recaptures and goldens only.
- For the native History Server, `gpg` and one opt-in fetch (network):

```sh
python3 -I bench/shs-native/fetch.py fetch
python3 -I bench/shs-native/fetch.py verify
```

## 1. Reproduce the captures and check V09

To recapture one version and compare with the committed captures, run:

```sh
python3 -I fixtures/capture/reproduce.py 4.1.4 all
python3 -I fixtures/capture/reproduce.py 3.5.10 all
```

Expected: `fixtures/reproduction.json` marks every case `reproduced`. To reconcile `analyse` with the matching History Server, run:

```sh
nice python3 -I goldens/capture.py --image 3.5.10 'fx1-3.5.10-*' eval-3.5.10-base-35
python3 -I tests/golden/test_v09.py --goldens goldens/shs-4.1.4 --goldens goldens/shs-3.5.10
python3 -I goldens/check.py --cmd './bloodpipe api {log} {endpoint}'
```

Expected: no unlisted difference; `goldens/check.py` reports 0 differing responses ([contracts/v09-reconciliation.md](./contracts/v09-reconciliation.md)).

## 2. Rehearse the scale suite

Rehearsals validate the harness and are never published. To rehearse on the smoke case, run:

```sh
python3 -I bench/gen/generate.py smoke
python3 -I bench/run.py shs smoke --native --reps 2 --rehearsal
python3 -I bench/run.py pair smoke --reps 2 --rehearsal   # the History Server and api, interleaved
python3 -I bench/run.py bloodpipe smoke --mode analyse --reps 2 --rehearsal
python3 -I bench/report.py bench/.out/runs/*-smoke-*/results.json
```

Expected: every repetition `validated`, each with an idle record marked `session: rehearsal` ([contracts/bench-results.md](./contracts/bench-results.md)).

Expected also: each cell's `stopping` record gives the warm repetitions used and why it stopped. To test the stopping rule on synthetic series, run:

```sh
python3 -I bench/stopping.py --self-test
```

To run the untimed ceiling check for the over-ceiling case (task T037; never published as a timing), run:

```sh
python3 -I bench/gen/generate.py hot10m-over --variants plain
python3 -I bench/run.py bloodpipe hot10m-over --mode analyse --reps 0 --rehearsal
```

Expected: exit 6, `RESOURCE_LIMIT`, an empty scratch directory. Only `n100k`, `n1m`, `hot1m` and the small captures are timed; `bench/report.py --final` refuses a 5M or 10M timing file.

## 3. Check the idle gate

To test the gate without measuring, run:

```sh
python3 -I bench/idle.py --self-test
python3 -I bench/idle.py preflight
bench/final.sh --dry-run
```

Expected: the self-test passes; preflight names anything running from [contracts/idle-gate.md](./contracts/idle-gate.md)'s denylist; the dry run prints the idle load distribution.

## 4. Generate the compatibility matrix

To regenerate and check the matrix, run:

```sh
python3 -I tests/run.py --report tests/report.json
python3 -I tools/compat/matrix.py --check tests/report.json
```

Locally this uses one platform's report, so the platforms column can differ from the committed file; CI's drift job passes both platforms' reports. `tests/report-local.json` is read automatically. Expected in CI: exit 0 when the committed `docs/compatibility.md` matches ([contracts/compatibility-matrix.md](./contracts/compatibility-matrix.md)).

## 5. Run the utility evaluation

The evaluation runs agent sessions, so it never overlaps the final session. To prepare and check it, run:

```sh
python3 -I eval/agent/setup_t22.py eval/.out/t22
python3 -I eval/agent/check_helper.py eval/.out/t22
```

Expected: the plan lists 572 runs (E3) and every helper answer equals `bloodpipe api`'s. After the runs:

```sh
python3 -I eval/agent/score_t22.py eval/.out/t22 > eval/results/T22.md
```

## 6. The final session (owner, last)

Close every agent session, stop Docker and Colima, turn off automatic macOS updates, and let the machine settle. Then run:

```sh
bench/final.sh --dry-run
bench/final.sh
```

`bench/final.sh` resumes from its progress file if interrupted. When it finishes, generate the published files from its raw data:

```sh
python3 -I bench/report.py --final --readme README.md
python3 -I bench/report.py --final --readme README.md --check
```

Expected: `bench/results/native.md` and the README block exist, every figure links a raw file, and the check exits 0 ([contracts/readme-performance.md](./contracts/readme-performance.md)).
