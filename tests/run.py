#!/usr/bin/env python3
"""Runs every end-to-end suite in a fixed order (SO-04).

Prints one line per suite, with its wall time, and exits non-zero if any
suite fails. With `--list`, prints the suites without running them. With
`--shard K/N`, runs (or lists) only shard K of the N-way split in SHARDS,
in SUITES order; CI runs each shard in its own job. `--check-shards` checks
that every split holds every suite exactly once; every run checks this too.
Expects a built ./bloodpipe; suites marked `venv` run under the .venv that
tests/setup.sh creates. The run itself uses no network.

Usage:
    python3 -I tests/run.py [--shard K/N] [--list]
    python3 -I tests/run.py --check-shards
"""

import os
import re
import subprocess
import sys
import time

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)

# (path relative to tests/, how to run it). Suites are added in the phase
# that writes them, so every listed suite exists and is expected to pass.
SUITES = [
    ("contract/test_registry.py", "python"),
    ("golden/test_vectors.py", "python"),
    ("golden/test_captures.py", "python"),
    ("inputs/test_damaged.py", "python"),
    ("inputs/test_zip.py", "python"),
    ("limits/test_zip_memory.py", "python"),
    ("limits/test_diff_memory.py", "python"),
    ("golden/test_views.py", "python"),
    ("golden/test_diffs.py", "python"),
    ("contract/test_fields.py", "python"),
    ("limits/test_ceilings.py", "python"),
    ("privacy/test_canaries.py", "python"),
    ("cli/test_exit_codes.py", "python"),
    ("contract/test_schema.py", "venv"),
    ("determinism/run.sh", "sh"),
    ("offline/run.sh", "sh"),
    ("policy/test_source_policy.py", "python"),
    ("inputs/test_rolling.py", "python"),
    ("limits/test_inventory_limits.py", "python"),
    ("limits/test_codec_limits.py", "python"),
    ("inputs/test_codecs.py", "python"),
    ("inputs/test_equivalence.py", "python"),
    ("golden/test_v09.py", "python"),
    ("inputs/test_vendor.py", "python"),
]

# The `api` suites of slice 001b, in their fixed order (task T003). Each is
# added here by the task that writes it.
API_SUITES = [
    ("jackson/test_pow10.py", "python"),
    ("api/test_cli.py", "python"),
    ("api/test_terminal.py", "python"),
    ("api/test_goldens.py", "python"),
    ("api/test_zip_input.py", "python"),
    ("api/test_logs_zip.py", "python"),
    ("api/test_cases.py", "python"),
    ("api/test_streams.py", "python"),
    ("api/test_ceilings.py", "python"),
    ("privacy/test_api_canaries.py", "python"),
    ("determinism/run_api.sh", "sh"),
    ("policy/test_api_policy.py", "python"),
    ("policy/test_exception_boundary.py", "python"),
    ("api/test_oracle_sensitivity.py", "python"),
]
SUITES = SUITES + API_SUITES

# The `serve` suites of slice 001c, in their fixed order (task T039). The
# hook program (tests/.out/bloodpipe-hooks, research R11) is built first.
SERVE_SUITES = [
    ("policy/test_serve_policy.py", "python"),
    ("serve/test_cli.py", "python"),
    ("serve/test_bind.py", "python"),
    ("serve/test_startup.py", "python"),
    ("serve/test_wire.py", "python"),
    ("serve/test_parity.py", "python"),
    ("serve/test_sets.py", "python"),
    ("serve/test_ceilings.py", "python"),
    ("serve/test_signals.py", "python"),
    ("serve/test_stream.py", "python"),
    ("serve/test_memory.py", "python"),
    ("serve/test_sockets.py", "python"),
    ("serve/test_privacy.py", "python"),
    ("serve/fuzz_wire.py", "python"),
]
SUITES = SUITES + SERVE_SUITES
SERVE_PATHS = {p for p, _ in SERVE_SUITES}
HOOKS = os.path.join(TESTS, ".out", "bloodpipe-hooks")


def build_hooks():
    """Builds the test-only hook program; never part of a release."""
    blood = os.environ.get("BLOOD") or "blood"
    proc = subprocess.run([blood, "--frozen", "build", "bloodpipe.testhooks.main", "-o", HOOKS], cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
    return proc.returncode == 0


# CI's splits of SUITES (ci.yml: three shards on macOS, two on Linux), by
# suite wall time measured in CI, so each shard takes about the same time.
# A suite added to SUITES must be added to one shard of every split, or every
# run fails (tests/run_tests.py checks this too). Rebalance from the
# `(N s)` times each CI shard prints.
SHARDS = {
    3: [
        [
            "contract/test_registry.py",
            "golden/test_vectors.py",
            "golden/test_captures.py",
            "golden/test_views.py",
            "golden/test_diffs.py",
            "contract/test_fields.py",
            "privacy/test_canaries.py",
            "cli/test_exit_codes.py",
            "contract/test_schema.py",
            "api/test_cases.py",
            "privacy/test_api_canaries.py",
            "policy/test_serve_policy.py",
            "serve/test_cli.py",
            "serve/test_bind.py",
            "serve/test_startup.py",
            "serve/test_sockets.py",
            "serve/test_privacy.py",
        ],
        [
            "determinism/run.sh",
            "offline/run.sh",
            "policy/test_source_policy.py",
            "api/test_goldens.py",
            "determinism/run_api.sh",
            "policy/test_api_policy.py",
            "policy/test_exception_boundary.py",
            "serve/test_wire.py",
            "serve/test_parity.py",
            "serve/test_sets.py",
            "serve/fuzz_wire.py",
        ],
        [
            "inputs/test_damaged.py",
            "inputs/test_zip.py",
            "limits/test_zip_memory.py",
            "limits/test_diff_memory.py",
            "limits/test_ceilings.py",
            "inputs/test_rolling.py",
            "limits/test_inventory_limits.py",
            "limits/test_codec_limits.py",
            "inputs/test_codecs.py",
            "inputs/test_equivalence.py",
            "golden/test_v09.py",
            "inputs/test_vendor.py",
            "jackson/test_pow10.py",
            "api/test_cli.py",
            "api/test_terminal.py",
            "api/test_zip_input.py",
            "api/test_logs_zip.py",
            "api/test_streams.py",
            "api/test_ceilings.py",
            "api/test_oracle_sensitivity.py",
            "serve/test_ceilings.py",
            "serve/test_signals.py",
            "serve/test_stream.py",
            "serve/test_memory.py",
        ],
    ],
    2: [
        [
            "contract/test_registry.py",
            "golden/test_vectors.py",
            "golden/test_captures.py",
            "golden/test_views.py",
            "golden/test_diffs.py",
            "contract/test_fields.py",
            "privacy/test_canaries.py",
            "cli/test_exit_codes.py",
            "contract/test_schema.py",
            "policy/test_source_policy.py",
            "api/test_cases.py",
            "privacy/test_api_canaries.py",
            "determinism/run_api.sh",
            "policy/test_api_policy.py",
            "policy/test_exception_boundary.py",
            "policy/test_serve_policy.py",
            "serve/test_cli.py",
            "serve/test_bind.py",
            "serve/test_startup.py",
            "serve/test_wire.py",
            "serve/test_parity.py",
            "serve/test_sets.py",
            "serve/test_sockets.py",
            "serve/test_privacy.py",
        ],
        [
            "inputs/test_damaged.py",
            "inputs/test_zip.py",
            "limits/test_zip_memory.py",
            "limits/test_diff_memory.py",
            "limits/test_ceilings.py",
            "determinism/run.sh",
            "offline/run.sh",
            "inputs/test_rolling.py",
            "limits/test_inventory_limits.py",
            "limits/test_codec_limits.py",
            "inputs/test_codecs.py",
            "inputs/test_equivalence.py",
            "golden/test_v09.py",
            "inputs/test_vendor.py",
            "jackson/test_pow10.py",
            "api/test_cli.py",
            "api/test_terminal.py",
            "api/test_goldens.py",
            "api/test_zip_input.py",
            "api/test_logs_zip.py",
            "api/test_streams.py",
            "api/test_ceilings.py",
            "api/test_oracle_sensitivity.py",
            "serve/test_ceilings.py",
            "serve/test_signals.py",
            "serve/test_stream.py",
            "serve/test_memory.py",
            "serve/fuzz_wire.py",
        ],
    ],
}

USAGE = "usage: tests/run.py [--shard K/N] [--list] | --check-shards"


def shard_errors(suites, shards):
    """Every way the splits in `shards` differ from one shard per suite."""
    paths = [p for p, _ in suites]
    errors = []
    for n, split in sorted(shards.items()):
        if len(split) != n:
            errors.append("split %d has %d shards" % (n, len(split)))
        seen = {}
        for k, shard in enumerate(split, 1):
            if not shard:
                errors.append("split %d: shard %d is empty" % (n, k))
            for p in shard:
                seen[p] = seen.get(p, 0) + 1
        for p in paths:
            if p not in seen:
                errors.append("split %d: %s is in no shard" % (n, p))
            elif seen[p] > 1:
                errors.append("split %d: %s is in more than one shard" % (n, p))
        for p in seen:
            if p not in paths:
                errors.append("split %d: %s is not in SUITES" % (n, p))
    return errors


def select(k, n):
    """Shard k (from 1) of the n-way split, in SUITES order."""
    chosen = set(SHARDS[n][k - 1])
    return [(p, how) for p, how in SUITES if p in chosen]


def parse_shard(value):
    m = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", value)
    if not m:
        return None
    k, n = int(m.group(1)), int(m.group(2))
    if n not in SHARDS or k > n:
        return None
    return k, n


def command(path, how):
    full = os.path.join(TESTS, path)
    if how == "sh":
        return ["/bin/sh", full]
    if how == "venv":
        return [os.path.join(ROOT, ".venv", "bin", "python"), "-I", full]
    return [sys.executable, "-I", full]


def main(argv):
    # goldens/check.py, which the api suites use, needs compression.zstd.
    if sys.version_info < (3, 14):
        print("tests/run.py needs Python 3.14 or later (compression.zstd); this is %d.%d"
              % sys.version_info[:2])
        return 1
    errors = shard_errors(SUITES, SHARDS)
    if errors:
        for e in errors:
            print("tests/run.py: SHARDS: %s" % e, file=sys.stderr)
        return 1
    if argv == ["--check-shards"]:
        print("every split holds each of %d suites once" % len(SUITES))
        return 0
    listing, shard, args = False, None, list(argv)
    while args:
        a = args.pop(0)
        if a == "--list" and not listing:
            listing = True
        elif a == "--shard" and shard is None and args:
            shard = parse_shard(args.pop(0))
            if shard is None:
                print("tests/run.py: --shard takes K/N with N one of %s and 1 <= K <= N"
                      % ", ".join(map(str, sorted(SHARDS))), file=sys.stderr)
                return 2
        else:
            print(USAGE, file=sys.stderr)
            return 2
    suites = select(*shard) if shard else SUITES
    if listing:
        for path, _ in suites:
            print(path)
        return 0
    # The generated inputs too large to commit (oracle/.gitignore), such as
    # oversized-line, are written first when missing, as oracle/check.py does.
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "oracle", "vectors", "generate.py"), "--missing"],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    failed = 0
    if any(p in SERVE_PATHS for p, _ in suites) and not build_hooks():
        print("FAIL building the hook program (tests/.out/bloodpipe-hooks)")
        return 1
    for path, how in suites:
        start = time.monotonic()
        proc = subprocess.run(command(path, how), cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        ok = proc.returncode == 0
        print("%s %s (%d s)" % ("ok  " if ok else "FAIL", path, round(time.monotonic() - start)))
        if not ok:
            failed += 1
            sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
        sys.stdout.flush()
    print("%s%d suites, %d failing" % ("shard %d/%d: " % shard if shard else "", len(suites), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
