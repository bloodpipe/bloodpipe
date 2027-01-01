#!/usr/bin/env python3
"""Runs every end-to-end suite in a fixed order (SO-04).

Prints one line per suite and exits non-zero if any suite fails. With
`--list`, prints the suites without running them. Expects a built
./bloodpipe; suites marked `venv` run under the .venv that tests/setup.sh
creates. The run itself uses no network.

Usage:
    python3 -I tests/run.py
    python3 -I tests/run.py --list
"""

import os
import subprocess
import sys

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
HOOKS = os.path.join(TESTS, ".out", "bloodpipe-hooks")


def build_hooks():
    """Builds the test-only hook program; never part of a release."""
    blood = os.environ.get("BLOOD") or "blood"
    proc = subprocess.run([blood, "--frozen", "build", "bloodpipe.testhooks.main", "-o", HOOKS], cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
    return proc.returncode == 0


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
    if argv == ["--list"]:
        for path, _ in SUITES:
            print(path)
        return 0
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    # The generated inputs too large to commit (oracle/.gitignore), such as
    # oversized-line, are written first when missing, as oracle/check.py does.
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "oracle", "vectors", "generate.py"), "--missing"],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    failed = 0
    if not build_hooks():
        print("FAIL building the hook program (tests/.out/bloodpipe-hooks)")
        return 1
    for path, how in SUITES:
        proc = subprocess.run(command(path, how), cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        ok = proc.returncode == 0
        print("%s %s" % ("ok  " if ok else "FAIL", path))
        if not ok:
            failed += 1
            sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
    print("%d suites, %d failing" % (len(SUITES), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
