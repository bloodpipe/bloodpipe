# Schema 1.1: changes from 1.0

The published schema `schema/report-1.1.schema.json` is slice 001a's `schema/report-1.0.schema.json` (identical to `specs/001-analyse-plain-log/contracts/report.schema.json`) with the changes below. Every change adds optional structure under a new minor version, as brief section 6 allows. Section 1 replaces 1.0's top-level `properties` for `result`, `error` and `warnings` and its `allOf`, because those name the `analyse` shapes only; every other 1.0 definition is kept and extended as sections 2 to 5 say. `schema/report-1.0.schema.json` stays published unchanged (001a research R14). The version number is subject to escalation E2 (spec Clarifications): if slice 002 publishes 1.1 first, these changes become 1.2 and are applied on top of 002's.

`additionalProperties: false` stays on every object with fixed properties. `$id` becomes `https://github.com/haemodynamics/bloodpipe/schema/report-1.1.schema.json`.

## 1. Envelope

The top-level `properties` become:

```json
"schema_version": {"const": "1.1"},
"tool_version": "<as 1.0>",
"command": {"enum": ["analyse", "diff"]},
"status": {"enum": ["complete", "partial", "inconclusive", "error"]},
"result": {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/analysis"}, {"$ref": "#/$defs/summary"}, {"$ref": "#/$defs/selection"}, {"$ref": "#/$defs/diff"}, {"$ref": "#/$defs/diff_summary"}, {"$ref": "#/$defs/diff_selection"}]},
"warnings": {"type": "array", "maxItems": 50, "items": {"$ref": "#/$defs/warning"}},
"warnings_omitted": {"$ref": "#/$defs/count"},
"error": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/error"}, {"$ref": "#/$defs/diff_error"}]}
```

1.0's `allOf` is replaced by two entries. The first narrows every field by command:

```json
{
  "if": {"properties": {"command": {"const": "diff"}}, "required": ["command"]},
  "then": {
    "properties": {
      "status": {"enum": ["complete", "inconclusive", "error"]},
      "result": {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/diff"}, {"$ref": "#/$defs/diff_summary"}, {"$ref": "#/$defs/diff_selection"}]},
      "error": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/diff_error"}]},
      "warnings": {"items": {"properties": {"side": {"enum": ["baseline", "candidate"]}}}}
    }
  },
  "else": {
    "properties": {
      "status": {"enum": ["complete", "partial", "error"]},
      "result": {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/analysis"}, {"$ref": "#/$defs/summary"}, {"$ref": "#/$defs/selection"}]},
      "error": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/error"}]},
      "warnings": {"items": {"properties": {"side": {"const": "input"}}}}
    }
  }
}
```

The second keeps 1.0's rule for `status` `error`, without naming a result shape:

```json
{
  "if": {"properties": {"status": {"const": "error"}}, "required": ["status"]},
  "then": {"properties": {"result": {"type": "null"}, "error": {"not": {"type": "null"}}, "warnings": {"maxItems": 0}, "warnings_omitted": {"const": 0}}},
  "else": {"properties": {"result": {"not": {"type": "null"}}, "error": {"type": "null"}}}
}
```

The `warning` definition's `side` becomes `{"enum": ["input", "baseline", "candidate"]}`; the first entry narrows it per command. 1.0's `error` definition is unchanged, so an `analyse` error with `side` is rejected.

## 2. New definitions

```json
"signed": {"type": "string", "pattern": "^(0|-?[1-9][0-9]*)$", "maxLength": 41},
"signed_ratio": {"type": "string", "pattern": "^(0\\.00|-?(0\\.(0[1-9]|[1-9][0-9])|[1-9][0-9]*\\.[0-9]{2}))$"},
"half": {"type": "string", "pattern": "^(0|[1-9][0-9]*)(\\.5)?$"},
"ratio_or_null": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/ratio"}]},
"half_or_null": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/half"}]},
"task_time": {
  "type": "object", "additionalProperties": false,
  "required": ["gc_ratio", "fetch_wait_ratio", "shuffle_write_ratio", "cpu_ratio", "scheduler_delay_ms"],
  "properties": {
    "gc_ratio": {"$ref": "#/$defs/ratio_or_null"},
    "fetch_wait_ratio": {"$ref": "#/$defs/ratio_or_null"},
    "shuffle_write_ratio": {"$ref": "#/$defs/ratio_or_null"},
    "cpu_ratio": {"$ref": "#/$defs/ratio_or_null"},
    "scheduler_delay_ms": {"$ref": "#/$defs/exact_or_null"}
  }
},
"wall_time": {
  "type": "object", "additionalProperties": false,
  "required": ["stage_covered_ms", "outside_stages_ms", "busy_ms", "idle_ms", "job_without_task_ms", "no_job_ms", "untimed_stage_attempts", "untimed_task_attempts", "untimed_jobs"],
  "properties": {
    "stage_covered_ms": {"$ref": "#/$defs/exact_or_null"},
    "outside_stages_ms": {"$ref": "#/$defs/exact_or_null"},
    "busy_ms": {"$ref": "#/$defs/exact_or_null"},
    "idle_ms": {"$ref": "#/$defs/exact_or_null"},
    "job_without_task_ms": {"$ref": "#/$defs/exact_or_null"},
    "no_job_ms": {"$ref": "#/$defs/exact_or_null"},
    "untimed_stage_attempts": {"$ref": "#/$defs/count"},
    "untimed_task_attempts": {"$ref": "#/$defs/count"},
    "untimed_jobs": {"$ref": "#/$defs/count"}
  }
},
"counter_values": {
  "type": "object", "additionalProperties": false,
  "required": ["<the 27 keys of data-model.md Counters, in order>"],
  "properties": {"<each key>": {"$ref": "#/$defs/exact_or_null"}}
},
"counter_samples": {
  "type": "object", "additionalProperties": false,
  "required": ["<the 27 keys>"],
  "properties": {"<each key>": {"$ref": "#/$defs/count"}}
},
"delta": {
  "type": "object", "additionalProperties": false,
  "required": ["before", "after", "absolute", "percent", "reason"],
  "properties": {
    "before": {"$ref": "#/$defs/exact_or_null"},
    "after": {"$ref": "#/$defs/exact_or_null"},
    "absolute": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/signed"}]},
    "percent": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/signed_ratio"}]},
    "reason": {"enum": [null, "PARTIAL_INPUT", "MISSING_METRIC", "UNTIMED_INTERVALS", "ZERO_BASELINE"]}
  }
}
```

The two placeholder entries stand for the 27 keys of data-model.md `Counters`, written out in the published file. `exact_or_null`, `ratio`, `count` and `code` are 1.0's definitions.

## 3. `analysis` and `stage`

- `analysis` gains, after `findings`, the required properties `wall_time` (`#/$defs/wall_time`), `task_time` (`#/$defs/task_time`), `counters` (`#/$defs/counter_values`) and `counter_samples` (`#/$defs/counter_samples`).
- `stage` gains, after `slowest_tasks`, the required property `task_time` (`#/$defs/task_time`).
- `selection` accepts the four new keys, with the same definitions.
- `summary` keeps its shape, but its `summary_stage.findings` becomes `{"type": "array", "maxItems": 4, "uniqueItems": true, "items": {"enum": ["DISK_SPILL", "FAILED_ATTEMPTS", "LONG_TASK_TAIL", "SHUFFLE_READ_TAIL"]}}`, because a summary row can now hold four codes (spec FND-05); `code_counts` already accepts any registry code.

## 4. `finding`

`code` becomes `{"enum": ["DISK_SPILL", "FAILED_ATTEMPTS", "LONG_TASK_TAIL", "SHUFFLE_READ_TAIL"]}`. The per-code `if`/`then` evidence branches become:

| Code | Required evidence keys, in order | Types |
| --- | --- | --- |
| `LONG_TASK_TAIL` | `duration_samples`, `median_ms`, `max_ms`, `ratio`, `slowest_task_id`, `drag_ms`, `p95_ms`, `slowest_read_bytes`, `median_read_bytes`, `read_ratio` | 1.0's for the first five; `half`, `exact`, `exact_or_null`, `half_or_null`, `ratio_or_null`. |
| `DISK_SPILL` | `disk_spill_bytes`, `measured_attempts`, `memory_spill_bytes`, `max_task_disk_spill_bytes`, `median_task_disk_spill_bytes`, `max_task_memory_spill_bytes`, `median_task_memory_spill_bytes` | 1.0's for the first two; `exact_or_null`, `exact`, `half`, `exact_or_null`, `half_or_null`. |
| `FAILED_ATTEMPTS` | `failed_count`, `total_attempts`, `killed_count`, `failed_duration_ms`, `failed_executor_run_ms`, `killed_duration_ms`, `killed_executor_run_ms` | 1.0's for the first two; `count`, then `exact_or_null` four times. |
| `SHUFFLE_READ_TAIL` | `readers`, `median_shuffle_read_bytes`, `max_shuffle_read_bytes`, `ratio`, `largest_task_id` | `count` (minimum 10), `half`, `exact`, `ratio_or_null`, `exact`. |

Each branch keeps `additionalProperties: false`.

## 5. `diff` definitions

```json
"diff_analysis": {
  "allOf": [{"$ref": "#/$defs/analysis"}],
  "properties": {"stages": {"maxItems": 5}}
},
"diff": {
  "type": "object", "additionalProperties": false,
  "required": ["baseline", "candidate", "comparability", "reasons", "settings_changes", "deltas"],
  "properties": {
    "baseline": {"$ref": "#/$defs/diff_analysis"},
    "candidate": {"$ref": "#/$defs/diff_analysis"},
    "comparability": {"enum": ["unverified", "changed"]},
    "reasons": {"type": "array", "uniqueItems": true, "items": {"$ref": "#/$defs/code"}, "minItems": 1},
    "settings_changes": {"type": "array", "maxItems": 11, "uniqueItems": true, "items": {
      "type": "object", "additionalProperties": false,
      "required": ["setting", "before", "after"],
      "properties": {
        "setting": {"enum": ["spark.memory.fraction", "spark.memory.storageFraction", "spark.sql.shuffle.partitions", "spark.default.parallelism", "spark.executor.memory", "spark.executor.cores", "spark.executor.instances", "spark.driver.memory", "spark.speculation", "spark.sql.adaptive.enabled", "spark.dynamicAllocation.enabled"]},
        "before": {"type": "string", "maxLength": 32, "pattern": "^((0|[1-9][0-9]{0,17})(\\.[0-9]{1,9})?|[1-9][0-9]{0,17}([bB]|[kKmMgGtTpP][bB]?)|[tT][rR][uU][eE]|[fF][aA][lL][sS][eE])$"},
        "after": {"type": "string", "maxLength": 32, "pattern": "^((0|[1-9][0-9]{0,17})(\\.[0-9]{1,9})?|[1-9][0-9]{0,17}([bB]|[kKmMgGtTpP][bB]?)|[tT][rR][uU][eE]|[fF][aA][lL][sS][eE])$"}
      }
    }},
    "deltas": {
      "type": "object", "additionalProperties": false,
      "required": ["runtime_ms", "executor_run_ms", "jvm_gc_ms", "input_bytes", "shuffle_read_bytes", "shuffle_write_bytes", "disk_spill_bytes", "memory_spill_bytes", "max_task_peak_execution_bytes", "stage_covered_ms", "outside_stages_ms", "busy_ms", "idle_ms", "job_without_task_ms", "no_job_ms"],
      "properties": {"<each key>": {"$ref": "#/$defs/delta"}}
    }
  }
},
"side_summary": {
  "type": "object", "additionalProperties": false,
  "required": ["status", "longest_stages", "finding_count", "warning_counts"],
  "properties": {
    "status": {"enum": ["complete", "partial"]},
    "longest_stages": {"type": "array", "maxItems": 3, "items": {
      "type": "object", "additionalProperties": false,
      "required": ["stage_id", "attempt_id", "outcome", "duration_ms", "findings"],
      "properties": {
        "stage_id": {"$ref": "#/$defs/exact"},
        "attempt_id": {"$ref": "#/$defs/exact"},
        "outcome": {"enum": ["succeeded", "failed", "unresolved"]},
        "duration_ms": {"$ref": "#/$defs/exact_or_null"},
        "findings": {"type": "array", "maxItems": 4, "uniqueItems": true, "items": {"enum": ["DISK_SPILL", "FAILED_ATTEMPTS", "LONG_TASK_TAIL", "SHUFFLE_READ_TAIL"]}}
      }
    }},
    "finding_count": {"$ref": "#/$defs/count"},
    "warning_counts": {"$ref": "#/$defs/code_counts"}
  }
},
"diff_summary": {
  "type": "object", "additionalProperties": false,
  "required": ["comparability", "reasons", "runtime_ms", "stage_covered_ms", "outside_stages_ms", "deltas", "baseline", "candidate"],
  "properties": {
    "comparability": {"enum": ["unverified", "changed"]},
    "reasons": {"type": "array", "uniqueItems": true, "items": {"$ref": "#/$defs/code"}, "minItems": 1},
    "runtime_ms": {"$ref": "#/$defs/delta"},
    "stage_covered_ms": {"$ref": "#/$defs/delta"},
    "outside_stages_ms": {"$ref": "#/$defs/delta"},
    "deltas": {"type": "object", "additionalProperties": false, "properties": {"<each of the eight metric keys>": {"$ref": "#/$defs/delta"}}},
    "baseline": {"$ref": "#/$defs/side_summary"},
    "candidate": {"$ref": "#/$defs/side_summary"}
  }
},
"diff_selection": {
  "type": "object", "additionalProperties": false, "minProperties": 1,
  "properties": {"<each key of diff>": "<as in diff>"}
},
"diff_error": {
  "type": "object", "additionalProperties": false,
  "required": ["code", "message", "side"],
  "properties": {
    "code": {"$ref": "#/$defs/code"},
    "message": {"type": "string", "pattern": "^[ -~]{1,200}$"},
    "side": {"enum": [null, "baseline", "candidate"]}
  }
}
```

Placeholder entries in angle brackets are written out in the published file. `diff_analysis` uses `allOf` so that 1.0's `analysis`, which closes its properties, governs every key; the `stages` bound is the only narrowing.

## 6. Fixtures

`schema/fixtures/` gains, for 1.1: `analyse-idle.json` and `analyse-summary-baseline-b.json` rewritten for 1.1 (the idle report, whose 1000 ms window has no stage, job or task, with `wall_time` `stage_covered_ms` `"0"`, `outside_stages_ms` `"1000"`, `busy_ms` `"0"`, `idle_ms` `"1000"`, `job_without_task_ms` `"0"`, `no_job_ms` `"1000"` and untimed counts 0, `task_time` all null, and `counters` all null with 0 samples); `diff-b-vs-c.json`, `diff-summary-b-vs-c.json`, `diff-inconclusive.json`; and `diff-error-<CODE>.json` for `USAGE` (side null) and for one input error per side. The 1.0 fixtures stay, validated against the 1.0 schema.
