#!/usr/bin/env python3
"""Runs every end-to-end suite in a fixed order (SO-04).

Prints one line per suite and exits non-zero if any suite fails. With
`--list`, prints the suites without running them. Expects a built
./bloodpipe; suites marked `venv` run under the .venv that tests/setup.sh
creates. The run itself uses no network.

With `--report PATH`, writes a JSON report after the run: each suite's ID
with `pass` or `fail`, the commit, the platform and the date, and no path
(slice 004 PUB-01; tools/compat/matrix.py reads it). With `--local`, runs
only the suites that need local-only fixtures (the fetched corpus or
fixtures/generated/), whose report is reviewed and committed as
tests/report-local.json. `--suite PATH` (repeatable) runs only the named
suites, by their listed ID or by a path.

Usage:
    python3 -I tests/run.py [--local] [--suite PATH]... [--report PATH]
    python3 -I tests/run.py [--local] --list
"""

import datetime
import json
import os
import platform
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


def resolve(path):
    if os.path.isabs(path):
        return path
    under_tests = os.path.join(TESTS, path)
    return under_tests if os.path.exists(under_tests) else os.path.join(ROOT, path)


def suite_id(path):
    return os.path.basename(path) if os.path.isabs(path) else path


def command(path, how):
    full = resolve(path)
    if how == "sh":
        return ["/bin/sh", full]
    if how == "bash":
        return ["bash", full]
    if how == "venv":
        return [os.path.join(ROOT, ".venv", "bin", "python"), "-I", full]
    return [sys.executable, "-I", full]


def platform_name():
    system = {"darwin": "macos", "linux": "linux"}.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    machine = {"aarch64": "arm64", "amd64": "x86_64"}.get(machine, machine)
    return "%s-%s" % (system, machine)


def git_commit():
    p = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else "unknown"


def parse(argv):
    opts = {"list": False, "local": False, "report": None, "suites": []}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--list":
            opts["list"] = True
        elif a == "--local":
            opts["local"] = True
        elif a in ("--report", "--suite") and i + 1 < len(argv):
            i += 1
            if a == "--report":
                opts["report"] = argv[i]
            else:
                opts["suites"].append(argv[i])
        else:
            return None
        i += 1
    return opts


def select(opts):
    pool = LOCAL_SUITES if opts["local"] else SUITES
    if not opts["suites"]:
        return list(pool)
    known = dict(SUITES + LOCAL_SUITES)
    chosen = []
    for s in opts["suites"]:
        if s in known:
            chosen.append((s, known[s]))
        else:
            chosen.append((os.path.abspath(s), "sh" if s.endswith(".sh") else "python"))
    return chosen


def write_report(path, opts, results):
    rep = {
        "format": 1,
        "commit": git_commit(),
        "platform": platform_name(),
        "date": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
        "local": opts["local"],
        "suites": [{"id": suite_id(p), "result": "pass" if ok else "fail"} for p, ok in results],
    }
    with open(path, "w") as f:
        json.dump(rep, f, indent=1)
        f.write("\n")


def main(argv):
    # goldens/check.py, which the api suites use, needs compression.zstd.
    if sys.version_info < (3, 14):
        print("tests/run.py needs Python 3.14 or later (compression.zstd); this is %d.%d"
              % sys.version_info[:2])
        return 1
    opts = parse(argv)
    if opts is None:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    suites = select(opts)
    if opts["list"]:
        for path, _ in suites:
            print(suite_id(path))
        return 0
    # The generated inputs too large to commit (oracle/.gitignore), such as
    # oversized-line, are written first when missing, as oracle/check.py does.
    if not opts["suites"]:
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "oracle", "vectors", "generate.py"), "--missing"],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    failed = 0
    results = []
    for path, how in suites:
        env = dict(os.environ, BLOODPIPE_LOCAL_SUITES="1") if opts["local"] else None
        proc = subprocess.run(command(path, how), cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=env)
        ok = proc.returncode == 0
        results.append((path, ok))
        print("%s %s" % ("ok  " if ok else "FAIL", suite_id(path)))
        if not ok:
            failed += 1
            sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
    print("%d suites, %d failing" % (len(suites), failed))
    if opts["report"]:
        write_report(opts["report"], opts, results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
