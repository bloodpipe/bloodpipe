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

## Vendor samples

The Databricks and EMR samples of the fetched Sync Computing corpus run through `analyse` against their approved order manifests and the reference reducer (slice 002 VEN-07) in `tests/inputs/test_vendor.py` (99 of 99 checks) and `tests/inputs/test_zip.py` (516 of 516 checks, the fetched ZIPs included), run on this host with the corpus fetched and `BLOODPIPE_LOCAL_SUITES=1`, under which a missing sample fails rather than skips.

## Differences

None. No response differs beyond the documented normalisations, so no defect is recorded under REF-07.
