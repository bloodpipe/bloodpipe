# Contract examples, slice 003

Each file is one complete `diff` document followed by LF, written by hand from the brief, this feature's [spec](../../spec.md) and the registry messages in `specs/001-analyse-plain-log/contracts/registry.md` and [registry.md](../registry.md). None was produced by Bloodpipe. A small script was used only to serialise the hand-chosen values compactly in key order.

| File | What it shows | Source of every value |
| --- | --- | --- |
| `diff-summary-b-vs-c.json` | `diff --summary --json` on section 12's B and C; 958 bytes. | Brief section 12 (runtimes 12000 and 15000, stage 7 attempt 0 from 101000 to 110000, both findings); section 7 (reasons and percent); data-model.md `DiffSummaryResult`. Every metric delta is 0, so `deltas` is empty. |
| `diff-usage.json` | A usage error in JSON mode, such as `diff --json B` with one path. | Registry `USAGE` message for `diff`; `side` null. |
| `diff-baseline-no-usable-events.json` | The baseline has no usable events; the candidate is not opened. | 001a registry `NO_USABLE_EVENTS`; side `baseline`. |
| `diff-strict-candidate-truncated-record.json` | `diff --strict --json` where the candidate's last record is truncated. | 001a registry `TRUNCATED_RECORD` meaning; side `candidate`. |
| `summary-baseline-b.json` | `analyse --summary --json` on baseline B under schema 1.1. | 001a's hand-written 879-byte `specs/001-analyse-plain-log/contracts/examples/summary-baseline-b.json` with `schema_version` changed to `"1.1"`, the only change this slice makes to the analyse summary. |
