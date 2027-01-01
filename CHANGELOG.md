# Changelog

This file records every notable change to Bloodpipe. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html). Each
release's notes on GitHub are its section here.

## [Unreleased]

The first release is 0.1.1. Version 0.1.0 is skipped and never released:
test runs of the release workflow left permanent public build attestations on
files named `bloodpipe-0.1.0-<target>.tar.gz`, so no released file may share
that name. The release workflow refuses a `v0.1.0` tag.

### Added

- `bloodpipe analyse PATH` reports where one Spark application attempt spent
  its time: wall time split into stage-covered, busy, idle and outside-stage
  time, job and task outcomes, resource totals, the longest stage attempts
  (`--top N`, default 5), and findings with the counters behind them:
  `LONG_TASK_TAIL`, `SHUFFLE_READ_TAIL`, `DISK_SPILL` and `FAILED_ATTEMPTS`.
- `bloodpipe diff BASELINE CANDIDATE` compares two runs: directional deltas
  with both values, and the reasons the runs might not be comparable, such as
  `VERSION_CHANGED`, `SETTINGS_CHANGED` or `PARTIAL_INPUT`. Stage IDs are
  never matched across runs.
- ZIP input: `analyse` and `diff` read a plain Spark listener event log, or a
  ZIP archive holding one, such as a History Server `/logs` download.
- JSON output (`--json`) under report schema 1.1, published in `schema/`, with
  a short summary view (`--summary`) for agents and `--fields` to select
  top-level result keys.
- Damaged and in-progress logs are reported as partial (exit 4) with the
  first occurrence of each defect; `--strict` refuses them instead (exit 3).
- Distinct exit codes from brief section 5, fixed resource ceilings (exit 6),
  and byte-identical output whatever the locale, time zone or terminal width.
- `bloodpipe serve [--port N] [--bind ADDR]... PATH...` answers the Spark
  History Server REST API (`/api/v1`) over HTTP, on loopback only (127.0.0.1
  and ::1 by default), for every input form `analyse` reads, with the pinned
  History Server's status codes, headers and bodies. It loads each PATH once,
  never re-reads it, runs in the foreground and stops on Ctrl-C (exit 130) or
  SIGTERM (exit 143) after letting open answers finish for up to 5 seconds.
- Release channels, available from the first release: GitHub Releases with
  SHA-256 checksums and build provenance attestations, `install.sh`, and the
  Homebrew tap `haemodynamics/tap`.

[Unreleased]: https://github.com/haemodynamics/bloodpipe/commits/main
