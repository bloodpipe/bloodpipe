# Contract: the README's Performance section

This contract fixes what the README may say about performance and from which raw data (spec PUB-06, PUB-07; brief section 14; constitution X; the accepted change of 31 December 2026).

## Where it lives

The section keeps its heading, `## Performance`. Everything between `<!-- performance:begin -->` and `<!-- performance:end -->` is written by `python3 -I bench/report.py --final --readme README.md` and by nothing else. Text outside the markers in that section is limited to one sentence linking the method (`bench/README.md`) and the full results (`bench/results/native.md`).

## What the block contains

In this order:

1. **The host**, from the pinned host record: model, chip, cores, memory, OS build, storage; and the date of the final session.
2. **The comparison table**, one row per case and variant with a full-protocol cell on both arms: the History Server's first answer and JVM peak, Bloodpipe `api`'s Q04 and peak, the two ratios, and the criterion 6 and 7 verdicts. Above it, one sentence per case and variant of the form "On this machine, for the 1-million-task plain log, the History Server took X s to its first answer and Bloodpipe took Y s.", with X and Y filled from the medians by the script.
3. **The section 14 budget table** for `analyse`, every case and variant, with pass or miss.
4. **Misses and limits**, linking `docs/limitations.md`, and one fixed sentence that the 10-million-task ceiling and the 4 GiB scratch limit are tested, not timed. No 5M or 10M figure appears (brief, accepted changes of 31 December 2026 on the scope of the published comparison); no ratio appears where the History Server failed in memory.
5. **Secondary Linux figures**, only when `bench/results/linux.md` exists, under a sub-heading that says they are secondary, with the runners' CPU models and the between-runner spread; otherwise the block has no Linux section.

Every figure carries a link to its raw file under `bench/results/raw/`.

## What it may not say

The block and the rest of the README may not:

- Claim a general speed-up, or say "faster than the History Server" without the case, variant and machine.
- Compare figures across hosts, cases, variants or configurations in one sentence.
- Quote the superseded container baseline (`bench/results/shs-baseline.md`) as a comparator; it may be linked as an earlier record.
- Quote a rehearsal, a rejected repetition, a cell that is not full protocol, or an agent session's wall time as a performance figure.
- Quote any figure from the 5M or 10M logs, or from the ceiling checks, as a performance figure.
- Mix community results (research R54) into the block.
- State a figure that `bench/report.py` did not produce from committed raw data.

## Check

`bench/report.py --final --readme README.md --check` regenerates the block and exits 1 when it differs from the README, so CI can detect a hand edit once the block exists.
