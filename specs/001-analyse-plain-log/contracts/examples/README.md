# Contract examples

These documents are written by hand from [registry.md](../registry.md), [fields.md](../fields.md) and brief sections 6 and 12, never from Bloodpipe output. Each is one compact JSON object and LF, exactly as Bloodpipe must emit it.

The files are:

| File | What it shows |
| --- | --- |
| `summary-baseline-b.json` | `analyse --summary --json` on section 12 baseline B: runtime 12000 ms, eight successes, 800 shuffle bytes, stage 7 attempt 0 with its two non-zero standout metrics and its findings, `DISK_SPILL` and `LONG_TASK_TAIL`. |
| `usage.json`, `no-usable-events.json`, `multiple-applications.json`, `unsupported-codec.json`, `resource-limit.json`, `ambiguous-archive.json`, `unsafe-archive-member.json`, `corrupt-archive.json` | Error envelopes with the registry's fixed messages. |
| `strict-truncated-record.json` | A `--strict` rejection carrying the warning code as the error code. |
