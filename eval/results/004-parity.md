# `api` parity with the History Server goldens, slice 004

Task T024 (spec REF-04, REF-06; brief section 15, V10). `bloodpipe api` is compared with the pinned History Server 4.1.4's recorded answers by `goldens/check.py`, which allows only the normalisations of `docs/shs-compatibility.md` and maps `api`'s exit status to the HTTP status (`spec001`). Nothing here comes from Bloodpipe's own output.

## Committed goldens, in CI

The committed goldens are compared in CI on every pull request, by `tests/api/test_goldens.py` (the slice 001 inputs, in the end-to-end suites) and by the `goldens-002` job (every FX1 capture and every set golden, in six shards). On the merge of slice 002 ([CI run 53027302218](https://github.com/haemodynamics/bloodpipe/actions/runs/53027302218), commit `0de3306`, pull request #3), every job passed:

| Shard | Inputs | Responses | Exact | Normalised | Differ | Not listed by the History Server |
| --- | --- | --- | --- | --- | --- | --- |
| 1 of 6 | 1 | 10,695 | 10,672 | 23 | 0 | 0 |
| 2 of 6 | 1 | 10,671 | 10,659 | 12 | 0 | 0 |
| 3 of 6 | 17 | 8,479 | 8,443 | 36 | 0 | 14: 10 refused, 4 listing nothing, as the History Server does |
| 4 of 6 | 5 | 8,753 | 8,680 | 73 | 0 | 0 |
| 5 of 6 | 5 | 8,729 | 8,658 | 71 | 0 | 0 |
| 6 of 6 | 6 | 9,000 | 8,906 | 94 | 0 | 0 |
| **Total** | **35** | **56,327** | **56,018** | **309** | **0** | **14** |

`tests/api/test_goldens.py` passed on macOS and Linux in the same run.

## Local goldens, on the macOS reference host

Local inputs are not committed, so their goldens live in `goldens/.local/` and are compared on this host. Run on 1 January 2027, a release build of branch `004-evaluation` after slices 001b and 002 merged, by:

```sh
python3 -I goldens/check.py --cmd './bloodpipe api {log} {endpoint}' --local 'fx1-4.1.4-zstd-l21' 'rx-*'
```

| Input | Responses | Exact | Normalised | Differ |
| --- | --- | --- | --- | --- |
| `fx1-4.1.4-zstd-l21` (Zstandard level 21, task T022) | 5,731 | 5,719 | 12 | 0 |
| The ten Spark 4.1.4 REF-01 recaptures (`rx-4.1.4-*`, the V09 request subset) | 40 | 28 | 12 | 0 |
| **Total** | **5,771** | **5,747** | **24** | **0** |

### The fetched public corpus

With the public corpus fetched (`fixtures/fetch.py`), its 56 inputs have History Server 4.1.4 goldens in `goldens/.local/shs-4.1.4`, captured on this host on 1 January 2027. They were compared on the same day with a release build of main at `b4f7d3f` (`--lto full`), by:

```sh
python3 -I goldens/check.py --cmd 'bench/.out/bin-main/bloodpipe api {log} {endpoint}' --local --jobs 2 \
  'apache-*' 'delight-*' 'sparkdoctor-*' 'sparklens-*' 'sync-*'
```

| Source | Inputs | Responses | Exact | Normalised | Differ | Not listed by the History Server | Several attempt logs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Apache Spark test logs (`apache-*`) | 21 | 2,284 | 2,056 | 228 | 0 | 0 | 3 |
| Delight example (`delight-*`) | 1 | 104 | 92 | 12 | 0 | 0 | 0 |
| SparkDoctor samples (`sparkdoctor-*`) | 17 | 247 | 235 | 12 | 0 | 16 | 0 |
| Sparklens example (`sparklens-*`) | 1 | 105 | 93 | 12 | 0 | 0 | 0 |
| Sync Computing samples (`sync-*`) | 16 | 30,350 | 30,289 | 56 | 5 | 12 | 0 |
| **Total** | **56** | **33,090** | **32,765** | **320** | **5** | **28** | **3** |

- **Not listed by the History Server (28):** `api` refuses every one, as the contract requires: 27 with `HISTORY_SERVER_CANNOT_LOAD` naming the missing field or the missing application start, and one nested archive with `NESTED_ARCHIVE`.
- **Several attempt logs (3):** `apache-broken-last-attempt-incomplete`, `apache-broken-previous-attempt-incomplete` and `apache-local-1430917381535-attempts` each hold two attempt logs of one application in one directory. `api` takes one log and refuses the directory with `UNSUPPORTED_LAYOUT`; merging attempts across PATHs is `serve`'s (slice 001b research R10), so these three are compared through `serve` (below).
- **Differ (5):** one defect, below.

### Several attempt logs, through `serve`

After slice 001c merged, the three directories of two attempt logs were served with each attempt log as one PATH, as the History Server reads its log directory, and every request of their goldens was sent over HTTP by 001c's parity harness. This used a release build of branch `004-evaluation` at `055e7b4` (main at `2649283` merged), run by:

```sh
SERVE_BINARY=<that build> python3 -I tests/serve/test_parity.py --root goldens/.local/shs-4.1.4 --no-zip \
  apache-broken-last-attempt-incomplete apache-broken-previous-attempt-incomplete apache-local-1430917381535-attempts
```

| Input | Responses per locale | Exact | Normalised | Differ |
| --- | --- | --- | --- | --- |
| `apache-broken-last-attempt-incomplete` | 139 | 124 | 15 | 0 |
| `apache-broken-previous-attempt-incomplete` | 139 | 124 | 15 | 0 |
| `apache-local-1430917381535-attempts` | 139 | 126 | 13 | 0 |

Each answer had the History Server's status, headers and body under both of the harness's locales (`LC_ALL=C TZ=UTC` and `LC_ALL=hu_HU.UTF-8 TZ=Pacific/Kiritimati`): 834 responses, 748 exact and 86 normalised. The merged attempts, their order and the application's name therefore match the History Server on all three.

## Vendor samples

The Databricks and EMR samples of the fetched Sync Computing corpus run through `analyse` against their approved order manifests and the reference reducer (slice 002 VEN-07) in `tests/inputs/test_vendor.py` (99 of 99 checks) and `tests/inputs/test_zip.py` (516 of 516 checks, the fetched ZIPs included), run on this host with the corpus fetched and `BLOODPIPE_LOCAL_SUITES=1`, under which a missing sample fails rather than skips.

## Differences

One defect, recorded under REF-07:

| Input | Responses | Difference | Cause | Fix |
| --- | --- | --- | --- | --- |
| `sync-emr_missing_sql_events` | 5: `/applications/application_1647382731662_0001/1/sql` with its four parameter variants | The History Server answers 404 `no such app: application_1647382731662_0001/1`; `api` answered 200 with invalid JSON (`"planDescription" : ,`). | SQL execution 1 has no start event, so it has no plan graph. `SqlResource` reads the plan graph of every execution it returns, and `withUI` turns the missing graph into `no such app`. | On main through slice 001c's task T047 (`bfaa166`); regression tests in `shs/engine_tests.blood` (main's, and a second in [pull request #9](https://github.com/haemodynamics/bloodpipe/pull/9)) and `tests/serve/test_sets.py` (pull request #9). |

With the fix, a release build of that branch matches every response of the 70 local inputs (the fetched corpus, `fx1-4.1.4-zstd-l21` and the `rx-*` recaptures: 94,161 responses, 93,115 exact, 629 normalised) apart from the three directories of several attempt logs above. Main fixed the same defect independently, in slice 001c's task T047 (`bfaa166`, merged with pull request #4), so pull request #9 now adds only tests: a second engine test and a `serve` check. Task T025 reran the finding comparison with a release build of branch `004-evaluation` at `055e7b4` (main at `2649283` merged): all 4,088 responses of `sync-emr_missing_sql_events` match (4,072 exact, 16 normalised, none differing).
