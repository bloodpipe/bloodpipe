#!/usr/bin/env python3
"""Runs every end-to-end suite in a fixed order (SO-04).

Prints one line per suite, with its wall time, and exits non-zero if any
suite fails. With `--list`, prints the suites without running them. With
`--shard K/N`, runs (or lists) only shard K of the N-way split in SHARDS,
in SUITES order; CI runs each shard in its own job. A suite in SPLITTABLE
can be cut into parts, each run with the suite's own `--shard K/M`.
`--check-shards` checks that every split holds every suite, or every part of
it, exactly once; every run checks this too.
Expects a built ./bloodpipe; suites marked `venv` run under the .venv that
tests/setup.sh creates. The run itself uses no network.

Usage:
    python3 -I tests/run.py [--shard K/N] [--list]
    python3 -I tests/run.py --check-shards
"""

import os
import re
import shutil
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
    ("limits/test_check_memory.py", "python"),
    ("golden/test_views.py", "python"),
    ("golden/test_diffs.py", "python"),
    ("golden/test_checks.py", "python"),
    ("contract/test_fields.py", "python"),
    ("limits/test_ceilings.py", "python"),
    ("privacy/test_canaries.py", "python"),
    ("cli/test_exit_codes.py", "python"),
    ("contract/test_schema.py", "venv"),
    ("determinism/run.sh", "sh"),
    ("offline/run.sh", "sh"),
    ("policy/test_source_policy.py", "python"),
    ("recipes/test_recipes.py", "python"),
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
# hook program (tests/.out/bloodpipe-hooks, research R11) is built first,
# by any run that includes one of them; offline/run.sh builds it itself.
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
    # ADR 0009, amendment of 1 January 2027: one hot stage's scratch.
    ("serve/test_hot_stage.py", "python"),
]
SUITES = SUITES + SERVE_SUITES
SERVE_PATHS = [p for p, _ in SERVE_SUITES]

# Slice 014 (task T022): byte-identical answers at every replay worker
# count. Cut into three parts, one per BLOOD_THREADS value (its own --shard).
S014_SUITES = [
    ("determinism/test_replay_workers.py", "python"),
]
SUITES = SUITES + S014_SUITES
# Slice 004's V07 gap tests (task T027; tests/privacy/v07-coverage.md).
V07_SUITES = [
    ("privacy/test_v07_forms.py", "python"),
    ("inputs/test_v07_changes.py", "python"),
    ("limits/test_v07_disk_full.py", "python"),
    ("inputs/test_v07_interrupt.py", "python"),
]
SUITES = SUITES + V07_SUITES
V07_PATHS = [p for p, _ in V07_SUITES]

# The `tui` suites of slice 006 (task T031), which run the explorer under a
# PTY; tests/tui/vt_selftest.py checks their screen oracle first. About 280 s
# on a loaded macOS host, most of it tests/tui/test_memory.py.
TUI_SUITES = [
    ("tui/vt_selftest.py", "python"),
    ("tui/test_cli.py", "python"),
    ("tui/test_session.py", "python"),
    ("tui/test_privacy.py", "python"),
    ("tui/test_determinism.py", "python"),
    ("tui/test_memory.py", "python"),
    # The README's stills are current (docs/brand/tui-shots.py).
    ("tui/test_shots.py", "python"),
]
SUITES = SUITES + TUI_SUITES
TUI_PATHS = [p for p, _ in TUI_SUITES]
HOOKS = os.path.join(TESTS, ".out", "bloodpipe-hooks")


def build_hooks():
    """Builds the test-only hook program; never part of a release. With no
    `blood` on PATH, as on the release workflow's toolchain-free verify
    runners, a prebuilt tests/.out/bloodpipe-hooks is used instead; with
    `blood`, it is always rebuilt, so a stale copy is never run."""
    blood = os.environ.get("BLOOD") or "blood"
    if shutil.which(blood) is None:
        if os.path.isfile(HOOKS) and os.access(HOOKS, os.X_OK):
            print("note: no `%s` on PATH; using the prebuilt hook program %s" % (blood, os.path.relpath(HOOKS, ROOT)))
            return True
        print("tests/run.py: the serve suites need the hook program %s, but there is no prebuilt one and no "
              "`%s` on PATH to build it; build it with `blood --frozen build bloodpipe.testhooks.main -o %s`"
              % (os.path.relpath(HOOKS, ROOT), blood, os.path.relpath(HOOKS, ROOT)))
        return False
    os.makedirs(os.path.dirname(HOOKS), exist_ok=True)
    proc = subprocess.run([blood, "--frozen", "build", "bloodpipe.testhooks.main", "-o", HOOKS], cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
    return proc.returncode == 0

# CI's splits of SUITES (ci.yml: five shards on macOS, two on Linux),
# balanced by the suite times of CI runs 53057471075 and 53073539422
# (seconds on macos-26 and ubuntu-24.04). api/test_cases.py alone took about
# 4,400 s on macOS, so it runs in parts: "api/test_cases.py K/M" runs part K
# of M (its own --shard, which cuts its requests by case and response), and a
# split that cuts a suite must hold every one of its M parts once. Every other
# suite is in exactly one shard of every split, or every run fails
# (tests/run_tests.py and tests/api/shard_tests.py check this). Rebalance from
# the `(N s)` times each CI shard prints.
SPLITTABLE = {"api/test_cases.py", "determinism/test_replay_workers.py"}

SHARDS = {
    5: [
        # Estimated macOS seconds per shard in the comments.
        # About 1,770 s.
        [
            "api/test_cases.py 1/8",
            "api/test_goldens.py",
            "api/test_zip_input.py",
        ],
        # About 1,530 s.
        [
            "contract/test_registry.py",
            "golden/test_vectors.py",
            "golden/test_captures.py",
            "golden/test_views.py",
            "golden/test_diffs.py",
            "golden/test_checks.py",
            "recipes/test_recipes.py",
            "contract/test_fields.py",
            "privacy/test_canaries.py",
            "cli/test_exit_codes.py",
            "contract/test_schema.py",
            "determinism/run.sh",
            "offline/run.sh",
            "api/test_cases.py 2/8",
            "api/test_cases.py 3/8",
            "privacy/test_api_canaries.py",
            "determinism/test_replay_workers.py 3/3",
        ],
        # About 1,580 s, with blood test (ci.yml runs it in this shard).
        [
            "inputs/test_damaged.py",
            "inputs/test_zip.py",
            "limits/test_zip_memory.py",
            "limits/test_diff_memory.py",
            "limits/test_check_memory.py",
            "limits/test_ceilings.py",
            "policy/test_source_policy.py",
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
            "api/test_logs_zip.py",
            "api/test_cases.py 4/8",
            "api/test_cases.py 5/8",
            "api/test_streams.py",
            "api/test_ceilings.py",
            # The serve suites (slice 001c): about 360 s in PR #4's CI runs,
            # in the lightest macOS shard (about 20 minutes measured).
        ] + SERVE_PATHS,
        # About 1,660 s.
        [
            "api/test_cases.py 6/8",
            "api/test_cases.py 7/8",
            "api/test_cases.py 8/8",
        ],
        # About 1,440 s, slice 014's first two worker counts (about 150 s
        # each, estimated from a local subset) and the tui suites (slice 006,
        # about 280 s).
        [
            "determinism/run_api.sh",
            "policy/test_api_policy.py",
            "policy/test_exception_boundary.py",
            "api/test_oracle_sensitivity.py",
            "determinism/test_replay_workers.py 1/3",
            "determinism/test_replay_workers.py 2/3",
            # Slice 004's V07 gap tests: about 3 minutes on the macOS reference host.
            # The tui suites (slice 006): about 280 s.
        ] + V07_PATHS + TUI_PATHS,
    ],
    2: [
        # Estimated Linux seconds per shard in the comments.
        # About 1,480 s.
        [
            "contract/test_registry.py",
            "golden/test_vectors.py",
            "golden/test_diffs.py",
            "golden/test_checks.py",
            "recipes/test_recipes.py",
            "contract/test_fields.py",
            "privacy/test_canaries.py",
            "cli/test_exit_codes.py",
            "policy/test_source_policy.py",
            "api/test_goldens.py",
            "api/test_cases.py 1/2",
            "determinism/run_api.sh",
            "policy/test_api_policy.py",
            "policy/test_exception_boundary.py",
            "determinism/test_replay_workers.py 1/3",
            "determinism/test_replay_workers.py 2/3",
            # The serve suites (slice 001c): about 360 s in PR #4's CI runs;
            # the tui suites (slice 006): about 280 s.
        ] + SERVE_PATHS + V07_PATHS + TUI_PATHS,
        # About 1,530 s, with blood test (ci.yml runs it in this shard).
        [
            "inputs/test_damaged.py",
            "inputs/test_zip.py",
            "limits/test_zip_memory.py",
            "limits/test_diff_memory.py",
            "limits/test_check_memory.py",
            "golden/test_captures.py",
            "golden/test_views.py",
            "limits/test_ceilings.py",
            "contract/test_schema.py",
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
            "api/test_zip_input.py",
            "api/test_logs_zip.py",
            "api/test_cases.py 2/2",
            "api/test_streams.py",
            "api/test_ceilings.py",
            "privacy/test_api_canaries.py",
            "api/test_oracle_sensitivity.py",
            "determinism/test_replay_workers.py 3/3",
        ],
    ],
}

USAGE = "usage: tests/run.py [--shard K/N] [--list] | --check-shards"
PART = re.compile(r"([1-9][0-9]*)/([1-9][0-9]*)")


def shard_errors(suites, shards, splittable=SPLITTABLE):
    """Every way the splits in `shards` differ from one shard per suite, or
    one shard per part of a suite cut into parts."""
    paths = [p for p, _ in suites]
    errors = []
    for n, split in sorted(shards.items()):
        if len(split) != n:
            errors.append("split %d has %d shards" % (n, len(split)))
        whole, parts = {}, {}
        for k, shard in enumerate(split, 1):
            if not shard:
                errors.append("split %d: shard %d is empty" % (n, k))
            for entry in shard:
                path, _, part = entry.partition(" ")
                if not part:
                    whole[path] = whole.get(path, 0) + 1
                    continue
                m = PART.fullmatch(part)
                if path not in splittable:
                    errors.append("split %d: %s cannot be cut into parts" % (n, path))
                elif not m or int(m.group(1)) > int(m.group(2)):
                    errors.append("split %d: %r is not a part K/M" % (n, entry))
                else:
                    parts.setdefault(path, []).append((int(m.group(1)), int(m.group(2))))
        for path, got in parts.items():
            ms = {m for _, m in got}
            m = max(ms)
            if len(ms) != 1 or sorted(got) != [(j, m) for j in range(1, m + 1)]:
                errors.append("split %d: %s needs each of its parts 1/M to M/M once, has %s"
                              % (n, path, ", ".join("%d/%d" % x for x in sorted(got))))
        for p in paths:
            count = whole.get(p, 0) + (1 if p in parts else 0)
            if count == 0:
                errors.append("split %d: %s is in no shard" % (n, p))
            elif count > 1:
                errors.append("split %d: %s is in more than one shard" % (n, p))
        for p in set(whole) | set(parts):
            if p not in paths:
                errors.append("split %d: %s is not in SUITES" % (n, p))
    return errors


def select(k, n):
    """Shard k (from 1) of the n-way split, as (path, how, part) in SUITES
    order; part is "K/M" for a part of a cut suite, otherwise None."""
    chosen = {}
    for entry in SHARDS[n][k - 1]:
        path, _, part = entry.partition(" ")
        chosen.setdefault(path, []).append(part or None)
    out = []
    for p, how in SUITES:
        for part in sorted(chosen.get(p, []), key=lambda x: int(x.split("/")[0]) if x else 0):
            out.append((p, how, part))
    return out


def parse_shard(value):
    m = PART.fullmatch(value)
    if not m:
        return None
    k, n = int(m.group(1)), int(m.group(2))
    if n not in SHARDS or k > n:
        return None
    return k, n


def command(path, how, part=None):
    full = os.path.join(TESTS, path)
    extra = ["--shard", part] if part else []
    if how == "sh":
        return ["/bin/sh", full] + extra
    if how == "venv":
        return [os.path.join(ROOT, ".venv", "bin", "python"), "-I", full] + extra
    return [sys.executable, "-I", full] + extra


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
        print("every split holds each of %d suites once, or each of its parts once" % len(SUITES))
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
    suites = select(*shard) if shard else [(p, how, None) for p, how in SUITES]
    if listing:
        for path, _, part in suites:
            print(path + (" " + part if part else ""))
        return 0
    # The generated inputs too large to commit (oracle/.gitignore), such as
    # oversized-line, are written first when missing, as oracle/check.py does.
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "oracle", "vectors", "generate.py"), "--missing"],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    failed = 0
    if any(p in SERVE_PATHS for p, _, _ in suites) and not build_hooks():
        print("FAIL building the hook program (tests/.out/bloodpipe-hooks)")
        return 1
    for path, how, part in suites:
        start = time.monotonic()
        proc = subprocess.run(command(path, how, part), cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        ok = proc.returncode == 0
        print("%s %s%s (%d s)" % ("ok  " if ok else "FAIL", path, " " + part if part else "",
                                   round(time.monotonic() - start)))
        if not ok:
            failed += 1
            sys.stdout.write(proc.stdout.decode("utf-8", "replace")[-4000:])
        sys.stdout.flush()
    print("%s%d suites, %d failing" % ("shard %d/%d: " % shard if shard else "", len(suites), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
