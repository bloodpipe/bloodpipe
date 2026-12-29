<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/bloodpipe-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/bloodpipe-light.svg">
    <img src="docs/brand/bloodpipe-light.svg" alt="Bloodpipe: where your Spark run spent its time. A stage timeline in which one long crimson task bar outlasts the rest while a heartbeat trace flatlines." width="1280">
  </picture>
</p>

# Bloodpipe

Bloodpipe is a native, offline command-line tool, written in
[Blood](https://blood-lang.org/), for Spark event logs. It tells you where a run
spent its time and what changed between two runs, and it gives coding agents the
same evidence as stable JSON.

**Status: feasibility (milestone M0).** Nothing is usable yet. The plan is in
[`docs/brief.md`](docs/brief.md) and progress is in [`docs/plan.md`](docs/plan.md).

## What it will do

```sh
bloodpipe analyse ./run --json
bloodpipe diff ./before ./after
bloodpipe check ./before ./after --comparable --max-runtime-increase-pct 10
```

- **Offline:** it reads local files only. Nothing is uploaded, and there is no
  telemetry.
- **Exact:** counters are reported exactly as Spark recorded them, and missing
  evidence is reported as missing, never as zero.
- **No invented causes:** findings are observations, such as a long task tail
  or spill, with the counters behind them.

## Licence

MIT. See [`LICENSE`](LICENSE).
