# Contract examples, slice 005

Each file is a whole `check` document with its final line feed, written by hand from the brief and this slice's spec. None was produced by Bloodpipe.

| File | Command | Derivation |
| --- | --- | --- |
| `check-summary-b-vs-c.json` | `check B C --comparable --max-runtime-increase-pct 10 --summary --json` | Slice 003's `diff-summary-b-vs-c.json` result, unchanged, with `policy` appended (spec CHK-05); `schema_version` 1.3, `command` `check`, status `breach` (AC-07: +25.00% over a 10.00% limit; 10000 × 3000 = 30,000,000 > 1000 × 12000 = 12,000,000). |
| `check-fields-policy-b-vs-c.json` | the same, `--fields policy` instead of `--summary` | Only `policy` (spec CHK-06). |
| `check-usage.json` | for example `check --json B C` (no runtime limit, E1 default) | The `USAGE` envelope with the `check` message and side null (spec CHK-03). |
| `check-baseline-no-usable-events.json` | `check --json --comparable --max-runtime-increase-pct 10 EMPTY B` | The baseline's fatal error with side `baseline` (spec US5 scenario 12). |

`check-summary-b-vs-c.json` is 1,240 bytes, within CHK-05's 8,192.
