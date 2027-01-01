# Text output additions, slice 011

Slice 001a's and slice 003's text contracts stay in force. This file adds one block to `analyse` and one to `diff`. `--summary` output is unchanged in both commands.

## `analyse`

After the `Task time` line and its following blank line, before `Settings:`, the report prints this block and a blank line:

```text
Work per unit of input (input is bytes read, retries included, not dataset size; GB is 10^9 bytes):
  wall time: <value> ms per input GB
  executor run time: <value> ms per input GB
  executor CPU time: <value> ms per input GB
  shuffle read: <value> bytes per input byte
  shuffle write: <value> bytes per input byte
  disk spill: <value> bytes per input byte
```

`<value>` is the JSON ratio string. A null value prints `n/a (<reason code>)` in place of the value and its unit, for example `  wall time: n/a (ZERO_INPUT)`.

Worked example, vector `efficiency-e`:

```text
Work per unit of input (input is bytes read, retries included, not dataset size; GB is 10^9 bytes):
  wall time: 6000.00 ms per input GB
  executor run time: 7500.00 ms per input GB
  executor CPU time: 3750.00 ms per input GB
  shuffle read: 0.60 bytes per input byte
  shuffle write: 0.20 bytes per input byte
  disk spill: 0.00 bytes per input byte
```

## `diff`

After the `Changes (candidate minus baseline):` block and its following blank line, before the baseline's stage attempts, the report prints this block and a blank line:

```text
Work per unit of input (candidate minus baseline; input is bytes read, not dataset size):
  wall time: <before> -> <after> ms per input GB, <absolute> (<percent>[, <reason>])
  executor run time: ... ms per input GB, ...
  executor CPU time: ... ms per input GB, ...
  shuffle read: <before> -> <after> bytes per input byte, <absolute> (<percent>[, <reason>])
  shuffle write: ... bytes per input byte, ...
  disk spill: ... bytes per input byte, ...
```

`<before>` and `<after>` are the JSON values, `n/a` when null. `<absolute>` is the JSON value with `+` added when it is positive and not `0.00`, or `n/a`. `<percent>` follows slice 003's rule: `+` added when positive and not `0.00`, then `%`, or `n/a`. `, <reason>` follows when the reason is not null, as in slice 003's change lines.

Worked example, pair `efficiency-input-doubled`:

```text
Work per unit of input (candidate minus baseline; input is bytes read, not dataset size):
  wall time: 6000.00 -> 3000.00 ms per input GB, -3000.00 (-50.00%)
  executor run time: 7500.00 -> 3750.00 ms per input GB, -3750.00 (-50.00%)
  executor CPU time: 3750.00 -> 1875.00 ms per input GB, -1875.00 (-50.00%)
  shuffle read: 0.60 -> 0.30 bytes per input byte, -0.30 (-50.00%)
  shuffle write: 0.20 -> 0.10 bytes per input byte, -0.10 (-50.00%)
  disk spill: 0.00 -> 0.00 bytes per input byte, 0.00 (-50.00%)
```
