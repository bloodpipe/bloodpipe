#!/usr/bin/env python3
"""Runs every end-to-end suite in a fixed order (SO-04).

Prints one line per suite, with its wall time, and exits non-zero if any
suite fails. With `--list`, prints the suites without running them. With
`--shard K/N`, runs (or lists) only shard K of the N-way split in SHARDS,
in SUITES order; CI runs each shard in its own job. `--check-shards` checks
that every split holds every suite exactly once; every run checks this too.
Expects a built ./bloodpipe; suites marked `venv` run under the .venv that
tests/setup.sh creates. The run itself uses no network.

With `--report PATH`, writes a JSON report after the run: each suite's ID
with `pass` or `fail`, the commit, the platform and the date, and no path
(slice 004 PUB-01; tools/compat/matrix.py reads it). With `--local`, runs
only the suites that need local-only fixtures (the fetched corpus,
fixtures/generated/, goldens/.local/), whose report is reviewed and
committed as tests/report-local.json. `--suite PATH` (repeatable) runs only
the named suites, by their listed ID or by a path.

Usage:
    python3 -I tests/run.py [--shard K/N] [--list] [--report PATH]
    python3 -I tests/run.py --local [--list] [--report PATH]
    python3 -I tests/run.py [--local] --suite PATH... [--report PATH]
    python3 -I tests/run.py --check-shards
"""

import datetime
import json
import os
import platform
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

# Slice 004's harness self-tests (bench/, eval/, fixtures/, tools/). They
# need no binary and run offline on small inputs. Paths are relative to the
# repository root; each is added by the task that writes it.
HARNESS_SUITES = [
    ("tests/contract/test_report.py", "python"),
    ("bench/host_tests.py", "python"),
    ("bench/idle_tests.py", "python"),
    ("bench/stopping_tests.py", "python"),
    ("bench/shs-native/fetch_tests.py", "python"),
    ("bench/run_tests.py", "python"),
    ("bench/gen/generate_tests.py", "python"),
    ("tools/compat/matrix_tests.py", "python"),
    ("eval/agent/setup_t22_tests.py", "python"),
    ("eval/agent/score_t22_tests.py", "python"),
    ("fixtures/capture/reproduce_tests.py", "python"),
    ("bench/report_tests.py", "python"),
    ("bench/final_tests.sh", "sh"),
    ("eval/agent/check_helper_tests.py", "python"),
    ("bench/linux_job_tests.sh", "bash"),
]

SUITES = SUITES + HARNESS_SUITES

# Suites that need local-only fixtures (the fetched corpus, fixtures/generated/,
# goldens/.local/). They run under --local, on the macOS reference host, with
# BLOODPIPE_LOCAL_SUITES=1 so a suite that also runs in CI uses its local
# fixtures too; tools/compat/rows.json's local rows rest on this report
# (slice 004 T050).
LOCAL_SUITES = [
    ("inputs/test_vendor.py", "python"),
    ("inputs/test_zip.py", "python"),
    ("golden/test_v09.py", "python"),
    ("eval/run_tests.py", "python"),
]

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
        ],
        [
            "determinism/run.sh",
            "offline/run.sh",
            "policy/test_source_policy.py",
            "api/test_goldens.py",
            "determinism/run_api.sh",
            "policy/test_api_policy.py",
            "policy/test_exception_boundary.py",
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
        ],
    ],
}

# Slice 004's harness self-tests are quick and need no binary: they run in the
# first shard of every split.
for _split in SHARDS.values():
    _split[0].extend(p for p, _ in HARNESS_SUITES)

USAGE = ("usage: tests/run.py [--shard K/N | --local] [--suite PATH]... [--list] [--report PATH] "
         "| --check-shards")


def resolve(path):
    if os.path.isabs(path):
        return path
    under_tests = os.path.join(TESTS, path)
    return under_tests if os.path.exists(under_tests) else os.path.join(ROOT, path)


def suite_id(path):
    return os.path.basename(path) if os.path.isabs(path) else path


def platform_name():
    system = {"darwin": "macos", "linux": "linux"}.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    machine = {"aarch64": "arm64", "amd64": "x86_64"}.get(machine, machine)
    return "%s-%s" % (system, machine)


def git_commit():
    p = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else "unknown"


def write_report(path, local, results):
    rep = {"format": 1, "commit": git_commit(), "platform": platform_name(),
           "date": datetime.datetime.now(datetime.timezone.utc).date().isoformat(), "local": local,
           "suites": [{"id": suite_id(p), "result": "pass" if ok else "fail"} for p, ok in results]}
    with open(path, "w") as f:
        json.dump(rep, f, indent=1)
        f.write("\n")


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
    full = resolve(path)
    if how == "sh":
        return ["/bin/sh", full]
    if how == "bash":
        return ["bash", full]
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
    local, report, named = False, None, []
    while args:
        a = args.pop(0)
        if a == "--list" and not listing:
            listing = True
        elif a == "--local" and not local:
            local = True
        elif a == "--report" and report is None and args:
            report = args.pop(0)
        elif a == "--suite" and args:
            named.append(args.pop(0))
        elif a == "--shard" and shard is None and args:
            shard = parse_shard(args.pop(0))
            if shard is None:
                print("tests/run.py: --shard takes K/N with N one of %s and 1 <= K <= N"
                      % ", ".join(map(str, sorted(SHARDS))), file=sys.stderr)
                return 2
        else:
            print(USAGE, file=sys.stderr)
            return 2
    if shard and (local or named):
        print(USAGE, file=sys.stderr)
        return 2
    if named:
        known = dict(SUITES + LOCAL_SUITES)
        suites = [(s, known[s]) if s in known else (os.path.abspath(s), "sh" if s.endswith(".sh") else "python")
                  for s in named]
    elif local:
        suites = list(LOCAL_SUITES)
    else:
        suites = select(*shard) if shard else SUITES
    if listing:
        for path, _ in suites:
            print(suite_id(path))
        return 0
    # The generated inputs too large to commit (oracle/.gitignore), such as
    # oversized-line, are written first when missing, as oracle/check.py does.
    if not named:
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "oracle", "vectors", "generate.py"), "--missing"],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    failed = 0
    results = []
    env = dict(os.environ, BLOODPIPE_LOCAL_SUITES="1") if local else None
    for path, how in suites:
        start = time.monotonic()
        proc = subprocess.run(command(path, how), cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=env)
        ok = proc.returncode == 0
        results.append((path, ok))
        print("%s %s (%d s)" % ("ok  " if ok else "FAIL", suite_id(path), round(time.monotonic() - start)))
        if not ok:
            failed += 1
            sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
        sys.stdout.flush()
    print("%s%d suites, %d failing" % ("shard %d/%d: " % shard if shard else "", len(suites), failed))
    if report:
        write_report(report, local, results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
