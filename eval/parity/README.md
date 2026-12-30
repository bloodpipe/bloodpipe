# Differential parity harness (U3)

This directory checks parity criteria 1 and 2 of `docs/utility-gate-2.md`: the prototype's `api` mode against the pinned Spark History Server 4.1.4, request by request. The contract it checks is `docs/shs-compatibility.md`.

## Run it

You need Docker with FX1's Spark 4.1.4 image and the public corpus fetched by `fixtures/fetch.py`. Then run these commands:

```sh
nice python3 -I eval/parity/shs_capture.py --corpus eval     # one History Server per input
python3 -I eval/parity/diff.py --corpus eval                 # prototype against the captures
nice python3 -I eval/parity/shs_capture.py --corpus apache   # optional extra coverage
python3 -I eval/parity/diff.py --corpus apache
```

## What it does

The scripts work as follows:

- `corpus.py` lists the inputs: the 20 U1 eval inputs (`eval`), and Spark's own History Server test logs (`apache`, extra coverage that does not count towards the gate).
- `shs_capture.py` copies each log alone into `.out/logs/<slug>/`, starts one container at a time (FX1's image digest, `--memory 4g`, no network, nice, only that directory mounted read-only), waits for the listing, and asks every request.
- `endpoints.py` builds the request list from the server's own answers: the application list with every documented filter, then every job, stage, stage attempt, task summary, task list, executor, RDD, SQL execution and log endpoint, each with its documented query parameters, plus error cases.
- `diff.py` asks the prototype the same requests for the same staged copy and compares bodies byte for byte, then applies only the normalisations N1 to N5 in `docs/shs-compatibility.md`.

Output goes to the gitignored `.out/`. Captures contain log content (application names, hosts, SQL), so never commit them.
