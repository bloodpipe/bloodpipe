# Contract: interleaved comparison pairs and the stopping rule

This contract fixes, before the final session, the order in which compared cells run and how many warm repetitions each cell runs (brief, "Accepted changes, 31 December 2026, later (owner decisions on the scope of the published comparison)"; research R53; spec SCL-03, SCL-05, SHC-07, SO-38). It is implemented in `bench/stopping.py` and `bench/run.py` (`pair`, `stop_now`, `pair_stop_now`), and tested on synthetic timing series by `bench/stopping_tests.py` and end to end by `bench/run_tests.py`. Changing it after the final session starts needs an accepted change in the brief.

## Bounds

Every cell has one first run, then at least **5** and at most **10** warm repetitions. A rehearsal may lower the maximum with `--reps N`; the minimum is then `min(5, N)`, and the cell's record states the bounds in force. Rehearsals are never published.

## Interleaved comparison pairs

The two cells of each comparison, the native History Server with its in-memory store and Bloodpipe `api` on the same case, variant and session, run as one pair (`bench/run.py pair`), so slow drift in the host's state (temperature, caches, background work) reaches both arms alike:

1. The History Server's first run. When no reference exists yet for the case and variant, its validated answers are saved as the reference; `api` validates against the saved reference, created from the first validated History Server run on that log (its answers are deterministic, which every warm run's comparison with its first run checks).
2. `api`'s first run, validated against them.
3. Warm pairs *j* = 1, 2, … : in odd pairs the History Server then `api`, in even pairs `api` then the History Server.

Each arm keeps its cold-start semantics: every History Server repetition is a fresh JVM with a fresh `SPARK_CONF_DIR`, local, store and home directory ([native-shs.md](./native-shs.md)), started after the previous one has stopped; every `api` repetition is ten fresh processes with private scratch. Both read the same hard-linked staged log. The idle gate and the host check run before every repetition of either arm. Nothing in the native History Server contract depends on the order of runs between arms.

If the History Server's in-memory first run fails, the pair ends with exit 4 and no `api` repetition runs, because `api` has no reference yet. `bench/final.sh` then runs the disk store as its own cell (if free space allows), whose validated answers become the reference, and then `api` as its own cell; neither gets a ratio verdict (SHC-06, SHC-07). If either first run fails otherwise (an invalid answer, an incomplete gate, a listener beyond loopback, a host mismatch), the pair stops, and the same test applies when a pair is resumed. A History Server run listening beyond loopback, or a host mismatch, also ends the pair during the warm pairs.

## When the rule is evaluated

Before each warm repetition (or warm pair) after the 5th, so after 5, 6, 7, 8 and 9 validated warm repetitions, the rule is evaluated on the validated warm repetitions so far: for a pair, on the first *k* warm repetitions of each arm, where *k* is the number of completed warm pairs. The cell or pair stops as soon as the rule says stop; otherwise it runs the next repetition, up to 10. A cell or pair whose first run fails stops at once (the edge cases of the spec). A cell or pair with any warm repetition that failed validation, failed or was incomplete is not full protocol: the rule is not evaluated, and it runs to its maximum so its record is complete.

## Verdicts and statistics

A cell or pair stops early only when every verdict it contributes to is decided under the stated statistic below. As the brief's accepted change says (revised in 7ed398d), this is a stated 95% rule, not a proof that more repetitions could not change the verdict.

| Cell | Verdicts | Statistic | Decided `pass` | Decided `miss` |
| --- | --- | --- | --- | --- |
| A History Server and `api` pair | Gate 2's criteria 6 and 7. | The 95% bootstrap interval of median(`api` Q04 wall time) ÷ median(History Server first answer), and of median(`api` peak RSS) ÷ median(JVM peak RSS), each arm's warm sample resampled independently. | Upper end at most 1/10 (criterion 6) and at most 1/4 (criterion 7). | Lower end above the threshold. |
| `bloodpipe-analyse`, `n100k` | Time budget 5 s; peak RSS budget 192 MiB. | Time: the 95% bootstrap interval of the median warm wall time. Peak: the largest peak RSS of the cell's validated runs, first run included, as `bench/report.py` judges it. | Time: upper end at most 5 s. Peak: the largest at most 90% of the budget. | Time: lower end above 5 s. Peak: the largest above the budget. |
| `bloodpipe-analyse`, `n1m` and `hot1m` | Time budget 60 s; peak RSS budget 256 MiB. | As above. | As above, at 60 s and 256 MiB. | As above. |
| `bloodpipe-analyse` on a real capture under 5 MiB decoded | Time budget 500 ms. | As above, time only. | Upper end at most 500 ms. | Lower end above 500 ms. |
| `bloodpipe-diff` | Slice 003's SO-23, on every validated run, first run included. | Each run's `diff` peak against its own threshold (the larger `analyse` peak plus 8 MiB). | Every run at most 90% of its threshold. | One run above its threshold. |
| A History Server memory cell run on its own (rehearsals only; the final session always pairs it) | None of its own; its figures are the denominators of criteria 6 and 7. | None (`pending`). | Never. | Never. |
| The History Server disk store; `ref-parser`; `api` on a capture; `api` on its own after an in-memory failure; every cell on an unpinned host (the Linux runners, E1, which publish per-runner medians and spreads and no verdict) | None. | None. | Not applicable. | Not applicable. |

Every interval uses B = 2,000 resamples and the 2.5th and 97.5th nearest-rank percentiles of the resampled statistic (ranks 50 and 1,950). The resampling generator is seeded with the first 16 hexadecimal digits of the SHA-256 of `R53 v1|<cell key>|<warm repetitions so far>`, where a pair's key is `pair/<case>/<variant>`, so a series always gives the same decision. Peak memory uses a fixed 10% margin rather than an interval, because a maximum only grows with more repetitions: a miss is final at once, and a pass is accepted early only with that margin.

A cell whose median is published without a verdict runs all 10 warm repetitions (the owner's decision, in the brief since 7ed398d): the disk store, the reference parser, `api` on a capture or on its own, a capture with no budget row, and every cell on the Linux runners. A cell whose verdicts are never all decided runs all 10.

## Record

Every format-2 `results.json` carries `stopping`; both cells of a pair carry the pair's record:

| Key | Contents |
| --- | --- |
| `rule` | `R53 v1`. |
| `min_warm`, `max_warm` | The bounds in force: 5 and 10, or a rehearsal's lower maximum. |
| `bootstrap_resamples`, `level`, `rss_margin` | 2,000, 0.95 and 0.10. |
| `cell_key` | The cell's key, or `pair/<case>/<variant>`. |
| `warm_used` | Warm repetitions the cell ran. |
| `reason` | Why it stopped: `every verdict decided after K warm repetitions: ...` with each verdict and its result, `maximum of 10 warm repetitions reached` (with `no verdict: the cell's median is published, so it runs all 10` at earlier evaluations), `the first run did not validate, so the cell stops` (or `a first run did not validate, so the pair stops`), or `a warm repetition did not validate, ...`. |
| `verdicts`, `last_evaluation` | The verdicts evaluated and, for each, its statistic, interval and decision at the last evaluation. |
| `paired_with` | For a pair: the other cell's arm and run directory. |
| `partner` | For `api` run on its own with a History Server partner: that cell's arm, configuration and start time. |

## Use in reports

`bench/report.py` counts a cell as full protocol only when its first run and every one of its K warm repetitions validated with accepted idle records on the pinned host, 5 ≤ K ≤ 10, the record's `warm_used` equals K, and either K is 10 or the reason is a decided stop. `bench/results/native.md` prints, for every cell, the warm repetitions used and the reason. The verdicts and figures themselves are always computed from all the cell's summarised repetitions by `bench/report.py`, never from the rule's intervals.
