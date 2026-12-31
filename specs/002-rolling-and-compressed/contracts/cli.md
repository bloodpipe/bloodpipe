# Command-line, text and field changes, slice 002

This file lists what slice 002 changes in 001a's command-line contract ([`cli.md`](../../001-analyse-plain-log/contracts/cli.md)), text layout ([`text-output.md`](../../001-analyse-plain-log/contracts/text-output.md)) and field dictionary ([`fields.md`](../../001-analyse-plain-log/contracts/fields.md)), and in 001b's and 001c's PATH definitions. Nothing else in those contracts changes. The implementing tasks edit those files to match, as 001b edited 001a's.

## PATH

For `analyse`, `api` and `serve`, PATH is one of (spec INV-01, ARC-01, SHS-01):

| Form | Example |
| --- | --- |
| A single event file, plain or compressed with Zstandard, gzip, or a gated codec (LZ4, Snappy, LZF). | `app-1.zstd`, `eventlog-2022-01-14--17-00.gz`, `local-1`. |
| A Spark v2 rolling directory. | `eventlog_v2_local-1/` or a renamed copy such as `before/`. |
| A Databricks rollover directory. | A log-delivery folder holding `eventlog` and `eventlog-<date>.gz`. |
| A ZIP holding one of the above, at its root or in one top-level folder. | A History Server `/logs` download. |

Syntax, option parsing, `--` and the evaluation order are unchanged. `goldens/check.py --cmd 'bloodpipe api {log} {endpoint}'` passes the staged directory itself for a rolling input, which `api` now accepts.

## Help

- `bloodpipe analyse --help`, `bloodpipe api --help` and `bloodpipe serve --help` gain one paragraph, fixed text:

  ```text
  PATH is one event log: a file (plain, Zstandard, gzip, LZ4, Snappy or LZF),
  a Spark rolling directory, a Databricks rollover directory, or a ZIP holding
  one of these. Give the directory of one application attempt, not a directory
  of many.
  ```

  A codec whose gate failed (COD-06) is left out of the list by the build that ships without it.
- `analyse --help`'s field list changes with `fields.md` below.

## Text output

The `Source:` line becomes:

```text
Source: <family>, Spark version <version or n/a>, <segments> segment(s)[, compacted]
```

`<family>` is `spark`, `databricks_classic` or `emr`; `segment` is singular for 1; `, compacted` appears only when `source.compacted` is true. A warning line for a whole-segment code shows ` (segment <N>)` and no line; a line-located warning first found in segment 1 keeps 001a's ` (first at line <L>)`, and one first found in a later segment shows ` (first at segment <N>, line <L>)` (implementation clarification, 31 December 2026). The summary layout's source line changes the same way. Nothing else in the text layout changes.

## Field dictionary

| Path | Change |
| --- | --- |
| `result.source.family` | `string`, enum: `spark`, `databricks_classic` (a Databricks metadata record with standard events) or `emr` (an `-amzn-` version tag). |
| `result.source.segments` | `integer`, count: files read, 1 to 10,000. |
| `result.source.compacted` | `boolean`: true when the rolling log starts from a compacted file. |
| `warnings[].segment` | `integer?`, count: one-based ordinal of the file in read order. |
| `warnings[].line` | `integer?`, count: one-based line within that file; null for codes about a whole file and for conditions found at end of input. |

## Schema

`schema/report-1.N.schema.json` (N the next free minor, research R16; slice 003 merged first with 1.1, so N is 2 and the file is `schema/report-1.2.schema.json`, decided 31 December 2026) is the 1.1 schema with exactly these changes:

- `$defs/analysis/properties/source/properties/family`: `{"enum": ["spark", "databricks_classic", "emr"]}`.
- `$defs/analysis/properties/source/properties/segments`: `{"type": "integer", "minimum": 1, "maximum": 10000}`.
- `$defs/analysis/properties/source/properties/compacted`: `{"type": "boolean"}`.
- `schema_version`'s constant: `"1.N"`.
- The `$id` and title name version 1.N.

`schema/fixtures/` gains one error fixture per new error code and one strict fixture per new partial warning code, built from [registry.md](./registry.md); `report-1.0.schema.json` stays unchanged.

## 001c

`specs/001c-serve/contracts/cli.md`'s PATH row ("a plain single event file or a ZIP holding one") reads as this file's PATH table; every other rule of 001c, the startup refusal and the note for an unlisted PATH included, stays.
