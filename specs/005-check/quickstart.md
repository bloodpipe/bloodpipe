# Quickstart: `check` (slice 005)

This walkthrough uses the section 12 vectors in `oracle/vectors/`. It needs a built `./bloodpipe` (`blood --frozen build bloodpipe.main -o bloodpipe`).

## Pass and breach

```sh
B=oracle/vectors/baseline-b/events.jsonl
C=oracle/vectors/candidate-c/events.jsonl
./bloodpipe check --comparable --max-runtime-increase-pct 10 "$B" "$C"; echo "exit $?"
```

The first line is `Check: breach` and the exit code is 5: wall time rose 25.00%, over the 10.00% limit. With `--max-runtime-increase-pct 25` the check passes with exit 0, because equality passes.

## See why a check is inconclusive

```sh
./bloodpipe check --json --fields policy --max-runtime-increase-pct 10 "$B" "$C"; echo "exit $?"
```

Without `--comparable`, `policy.reasons` is `["COMPARABLE_NOT_ASSERTED"]` and the exit code is 4. The runtime limit still shows its figures.

## Add metric limits

```sh
./bloodpipe check --comparable --max-runtime-increase-pct 10 \
  --max-stage-covered-increase-pct 0 --max-disk-spill-increase-bytes 0 \
  --max-failed-attempts-increase 0 "$B" "$C"
```

Stage-covered time, disk spill and failed attempts are unchanged, so those limits pass; the runtime limit still breaches, so the check breaches (exit 5). The 3,000 ms increase lies outside every stage.

## Gate a CI job

```sh
recipes/check-gate.sh out/check.json -- ./bloodpipe check --json --comparable \
  --max-runtime-increase-pct 10 "$B" "$C"
BLOODPIPE_GATE_MODE=enforce recipes/check-gate.sh out/check.json -- ./bloodpipe check --json \
  --comparable --max-runtime-increase-pct 10 "$B" "$C"
```

The first run (advisory) prints `bloodpipe check: breach (advisory): a limit was exceeded; the job continues` and exits 0; the second (enforce) prints `bloodpipe check: breach (exit 5): a limit was exceeded` and exits 5, Bloodpipe's own code. See `recipes/github-actions-check.yml` and `recipes/opencode-check.md`.

## Run the slice's tests

```sh
nice -n 10 blood test
python3 -I oracle/check.py
python3 -I tests/golden/test_checks.py
python3 -I tests/recipes/test_recipes.py
```
