# Schema 1.3: changes from 1.2

The published schema `schema/report-1.3.schema.json` is `schema/report-1.2.schema.json` with the changes below. Every change adds structure under a new minor version, as brief section 6 allows; `schema/report-1.2.schema.json` stays published unchanged. If slice 005 publishes 1.3 first, these changes become 1.4 and are applied on top of 005's (spec, "Coordination with slice 005").

`additionalProperties: false` stays on every object with fixed properties. `$id` becomes `https://github.com/haemodynamics/bloodpipe/schema/report-1.3.schema.json`; `schema_version` becomes `{"const": "1.3"}`.

## 1. New definitions

```json
"efficiency_entry": {
  "type": "object", "additionalProperties": false,
  "required": ["value", "reason"],
  "properties": {
    "value": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/ratio"}]},
    "reason": {"enum": [null, "MISSING_INPUT", "INCOMPLETE_INPUT", "ZERO_INPUT", "MISSING_METRIC", "INCOMPLETE_METRIC"]}
  },
  "oneOf": [
    {"properties": {"value": {"type": "null"}, "reason": {"type": "string"}}},
    {"properties": {"value": {"type": "string"}, "reason": {"type": "null"}}}
  ]
},
"efficiency": {
  "type": "object", "additionalProperties": false,
  "required": ["wall_ms_per_input_gb", "executor_run_ms_per_input_gb", "executor_cpu_ms_per_input_gb", "shuffle_read_bytes_per_input_byte", "shuffle_write_bytes_per_input_byte", "disk_spill_bytes_per_input_byte"],
  "properties": {"<each key>": {"$ref": "#/$defs/efficiency_entry"}}
},
"ratio_delta": {
  "type": "object", "additionalProperties": false,
  "required": ["before", "after", "absolute", "percent", "reason"],
  "properties": {
    "before": {"$ref": "#/$defs/ratio_or_null"},
    "after": {"$ref": "#/$defs/ratio_or_null"},
    "absolute": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/signed_ratio"}]},
    "percent": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/signed_ratio"}]},
    "reason": {"enum": [null, "PARTIAL_INPUT", "MISSING_METRIC", "ZERO_BASELINE"]}
  }
},
"efficiency_deltas": {
  "type": "object", "additionalProperties": false,
  "required": ["<the six keys, in order>"],
  "properties": {"<each key>": {"$ref": "#/$defs/ratio_delta"}}
}
```

Placeholders in angle brackets are written out in the published file. `ratio`, `ratio_or_null` and `signed_ratio` are the existing definitions.

## 2. `analysis` and `selection`

- `analysis` gains, after `counter_samples`, the required property `efficiency` (`#/$defs/efficiency`). `diff_analysis` inherits it through its `allOf`.
- `selection` accepts `efficiency` with the same definition.
- `summary` is unchanged.

## 3. `diff` and `diff_selection`

- `diff` gains, after `deltas`, the required property `efficiency_deltas` (`#/$defs/efficiency_deltas`).
- `diff_selection` accepts `efficiency_deltas` with the same definition.
- `diff_summary` is unchanged.

## 4. Fixtures

`schema/fixtures/1.3/` holds, written by hand from the oracle expectations: `analyse-efficiency-e.json` (every value defined), `analyse-idle.json` (every value `MISSING_INPUT`), `diff-efficiency-input-doubled.json` (the doubled-input pair, with `INPUT_BYTES_CHANGED`) and `diff-efficiency-partial.json` (`PARTIAL_INPUT` throughout). The 1.0, 1.1 and 1.2 fixtures stay, each validated against its own schema.
