# Quickstart: check the replay pipeline (slice 014)

These steps check the slice on a built tree. Each runs only what the slice
touches; `tests/run.py` runs everything in CI.

## Build and unit tests

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check && blood lint && blood build -o bloodpipe
nice -n 10 blood test shs/pipeline_tests.blood shs/replay_tests.blood shs/listing_tests.blood shs/engine_tests.blood
```

## Byte-identical answers at every worker count

To run one worker count of the determinism suite (part 2 of 3 is
`BLOOD_THREADS=2`, one worker):

```sh
nice -n 10 python3 -I tests/determinism/test_replay_workers.py --shard 2/3
```

## The listing scope

To see a refused synthetic case answer its listing routes:

```sh
nice -n 10 python3 -I tests/api/test_cases.py synthetic-sql-plan-deep synthetic-number-fraction
```

## Direction on n100k (not a published figure)

To compare the single-thread path with the default on the same machine, in
one session:

```sh
BLOOD_THREADS=1 /usr/bin/time -l ./bloodpipe api N100K.jsonl /applications/APP/stages > /dev/null
/usr/bin/time -l ./bloodpipe api N100K.jsonl /applications/APP/stages > /dev/null
```

`BLOOD_THREADS=1` gives `W` = 0. Record the host's load average with each run.
