#!/usr/bin/env python3
"""Self-test for bench/gen/generate.py's slice 004 cases (SCL-01, SCL-02; research R44, R47).

Runs the generator in process at a reduced scale (the `tasks` override, which
takes the same code paths as a full run) and checks:

- `n10m` derives 1,000 executed stages from 10,000,000 attempts, and at a
  reduced scale its normal shape holds exactly the requested terminal
  attempts, task starts and task ends;
- `hot10m` puts exactly the requested attempts in one stage, and
  `hot10m-over` exactly one more, in the same stage, as a successful task;
- `hot10m-over` is plain only, and `zstd21` belongs to `n100k` only;
- the free-space guard refuses below the variant's estimate plus 10%, and
  proceeds at exactly that figure;
- `--one-variant` writes one variant and keeps the manifest entries of
  variants written earlier for the same stream;
- the `zstd21` variant is Zstandard level 21 with a 64 MiB window and decodes
  to the plain stream;
- `smoke`, an existing case, still decodes to its committed digest.

Counts are taken from the written log, not from the generator's own counters.
Everything is written to a temporary directory and removed afterwards.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile

try:
    from compression import zstd
except ImportError:  # pragma: no cover
    sys.exit("generate_tests.py needs Python 3.14 or later (compression.zstd)")

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.dirname(HERE)
MANIFESTS = os.path.join(BENCH, "results", "manifests")


def load_generator():
    spec = importlib.util.spec_from_file_location("bench_generate", os.path.join(HERE, "generate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = load_generator()
FAILURES = []


def check(cond, msg):
    if not cond:
        FAILURES.append(msg)
        print("  FAIL: " + msg)
    return cond


def quiet(fn, *a, **k):
    """Call fn with stdout captured; return (result, SystemExit or None)."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            return fn(*a, **k), None
    except SystemExit as e:
        return None, e


def task_events(path):
    """Count task starts and ends in a plain log, and the stages they belong to."""
    starts = ends = ok_ends = 0
    stages = set()
    with open(path, "rb") as f:
        for line in f:
            if line.startswith(b'{"Event":"SparkListenerTaskStart"'):
                starts += 1
                stages.add(json.loads(line)["Stage ID"])
            elif line.startswith(b'{"Event":"SparkListenerTaskEnd"'):
                e = json.loads(line)
                ends += 1
                stages.add(e["Stage ID"])
                ok_ends += e["Task End Reason"]["Reason"] == "Success"
    return starts, ends, ok_ends, stages


def output(manifest, variant):
    return [o for o in manifest["outputs"] if o["variant"] == variant]


def plain_path(root, manifest):
    return os.path.join(BENCH, output(manifest, "plain")[0]["files"][0]["path"])


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def decode_all(path):
    """Decode every frame of a Zstandard file; return (bytes, window sizes of each frame)."""
    data = open(path, "rb").read()
    out, windows = bytearray(), []
    while data:
        windows.append(window_size(data))
        d = zstd.ZstdDecompressor()
        out += d.decompress(data)
        if not d.eof:
            raise AssertionError("truncated frame in %s" % path)
        data = d.unused_data
    return bytes(out), windows


def window_size(frame):
    """Window size from a Zstandard frame header (RFC 8878 section 3.1.1.1)."""
    if frame[:4] != b"\x28\xb5\x2f\xfd":
        raise AssertionError("not a Zstandard frame")
    fhd = frame[4]
    single = fhd >> 5 & 1
    fcs_flag = fhd >> 6
    if not single:
        wd = frame[5]
        exp, mant = wd >> 3, wd & 7
        base = 1 << (10 + exp)
        return base + (base // 8) * mant
    # Single segment: the window is the content size.
    did = [0, 1, 2, 4][fhd & 3]
    size = [1, 2, 4, 8][fcs_flag]
    v = int.from_bytes(frame[5 + did:5 + did + size], "little")
    return v + 256 if size == 2 else v


# ------------------------------------------------------------------ tests

def test_case_table():
    print("case table")
    for c in ("n10m", "hot10m", "hot10m-over"):
        if not check(c in gen.CASES, "case %s is missing" % c):
            return
    check(gen.CASES["n10m"]["tasks"] == 10_000_000 and not gen.CASES["n10m"]["hot"], "n10m is not 10,000,000 normal")
    check(gen.CASES["hot10m"]["tasks"] == 10_000_000 and gen.CASES["hot10m"]["hot"], "hot10m is not 10,000,000 hot")
    check(gen.CASES["hot10m-over"]["tasks"] == 10_000_001 and gen.CASES["hot10m-over"]["hot"],
          "hot10m-over is not 10,000,001 hot")
    budgets = gen.stage_budgets(10_000_000, False)
    check(len(budgets) == 1000 and sum(budgets) == 10_000_000,
          "n10m derives %d stages holding %d attempts, want 1000 and 10,000,000" % (len(budgets), sum(budgets)))
    check(gen.stage_budgets(1_000_000, False) == [10_000] * 100, "n1m's stage split changed")
    check(gen.stage_budgets(10_000_000, True) == [10_000_000], "hot10m is not one stage")
    check(gen.allowed_variants("hot10m-over") == ["plain"], "hot10m-over is not plain only")
    check("zstd21" in gen.allowed_variants("n100k"), "n100k has no zstd21 variant")
    for c in ("smoke", "n1m", "n5m", "hot1m", "n10m", "hot10m"):
        check("zstd21" not in gen.allowed_variants(c), "%s allows zstd21" % c)
        check(gen.default_variants(c) == ["plain", "zstd", "rolling"], "%s default variants changed" % c)
    check(gen.default_variants("n100k") == ["plain", "zstd", "rolling"], "n100k's default variants changed")


def test_normal_shape(tmp):
    print("n10m shape at 4,000 attempts")
    m, err = quiet(gen.generate, "n10m", tmp, ["plain"], True, tasks=4_000)
    if not check(err is None, "n10m refused: %s" % err):
        return
    starts, ends, _, stages = task_events(plain_path(tmp, m))
    check(starts == 4_000 and ends == 4_000, "n10m wrote %d starts and %d ends, want 4,000 each" % (starts, ends))
    check(m["counts"]["terminal_attempts"] == 4_000, "n10m manifest counts %d attempts" % m["counts"]["terminal_attempts"])
    check(m["counts"].get("task_starts") == 4_000 and m["counts"].get("task_ends") == 4_000,
          "n10m manifest lacks exact task_starts and task_ends")
    check(m["intended_terminal_attempts"] == 4_000 and m.get("test_tasks") == 4_000,
          "a reduced-scale manifest does not record its override")
    check(m["case"] == "n10m" and m["app_id"].endswith("-%04d" % gen.CASE_NUMBERS["n10m"]), "n10m app ID is wrong")


def test_hot_shapes(tmp):
    print("hot10m and hot10m-over at 3,000 attempts")
    m, err = quiet(gen.generate, "hot10m", tmp, ["plain"], True, tasks=3_000)
    if not check(err is None, "hot10m refused: %s" % err):
        return
    starts, ends, ok_hot, stages = task_events(plain_path(tmp, m))
    check(starts == 3_000 and ends == 3_000, "hot10m wrote %d starts and %d ends, want 3,000" % (starts, ends))
    check(len(stages) == 1, "hot10m tasks span stages %s" % sorted(stages))
    hot_sha = m["counts"]["decoded_sha256"]

    m2, err = quiet(gen.generate, "hot10m-over", tmp, ["plain"], True, tasks=3_001)
    if not check(err is None, "hot10m-over refused: %s" % err):
        return
    starts2, ends2, ok_over, stages2 = task_events(plain_path(tmp, m2))
    check(starts2 == 3_001 and ends2 == 3_001, "hot10m-over wrote %d starts and %d ends, want 3,001" % (starts2, ends2))
    check(stages2 == stages, "hot10m-over's tasks are not in hot10m's one stage: %s" % sorted(stages2))
    check(ok_over == ok_hot + 1, "the extra task is not a success (%d successes against %d)" % (ok_over, ok_hot))
    check(m2["counts"]["terminal_attempts"] == 3_001, "hot10m-over counts %d attempts" % m2["counts"]["terminal_attempts"])
    check(m2["counts"]["decoded_sha256"] != hot_sha, "hot10m-over is the same stream as hot10m")
    for v in ("zstd", "rolling"):
        _, err = quiet(gen.generate, "hot10m-over", tmp, [v], True, tasks=3_001)
        check(err is not None, "hot10m-over accepted the %s variant" % v)
    _, err = quiet(gen.generate, "hot10m", tmp, ["zstd21"], True, tasks=1_000)
    check(err is not None, "hot10m accepted the zstd21 variant")


def test_free_space_guard(tmp):
    print("free-space guard")
    need = gen.space_needed("n10m", ["plain"], 2_000)
    per = gen.n1m_bytes_per_attempt()
    want = int(per["plain"] * 2_000 * 1.1)
    check(abs(need - want) <= 1, "plain estimate %d, want %d (n1m bytes per attempt times 1.1)" % (need, want))
    check(gen.space_needed("n100k", ["zstd21"], 2_000) == gen.space_needed("n100k", ["zstd"], 2_000),
          "zstd21 is not sized from n1m's Zstandard bytes")
    check(gen.space_needed("n10m", ["plain", "zstd"], 2_000)
          >= gen.space_needed("n10m", ["plain"], 2_000) + gen.space_needed("n10m", ["zstd"], 2_000) - 1,
          "two variants are not sized as their sum")
    full = gen.space_needed("n10m", ["plain"], None)
    check(70e9 < full < 71e9, "n10m plain estimate is %.1f GB, want about 70.6 GB" % (full / 1e9))
    real = gen.free_space
    try:
        out = os.path.join(tmp, "guard")
        gen.free_space = lambda path: need - 1
        _, err = quiet(gen.generate, "n10m", out, ["plain"], True, tasks=2_000)
        check(err is not None and "free" in str(err.code), "the guard did not refuse with one byte short")
        check(not os.path.exists(os.path.join(out, "n10m")), "the guard wrote output before refusing")
        gen.free_space = lambda path: need
        m, err = quiet(gen.generate, "n10m", out, ["plain"], True, tasks=2_000)
        check(err is None and m["counts"]["terminal_attempts"] == 2_000, "the guard refused at exactly the estimate")
        gen.free_space = lambda path: 0
        _, err = quiet(gen.main, ["n10m", "--variants", "plain", "--test-tasks", "2000", "--out", out])
        check(err is not None, "the command line skipped the guard")
    finally:
        gen.free_space = real


def test_one_variant(tmp):
    print("--one-variant")
    out = os.path.join(tmp, "one")
    _, err = quiet(gen.main, ["hot10m", "--one-variant", "--variants", "plain,zstd", "--test-tasks", "1000", "--out", out])
    check(err is not None, "--one-variant accepted two variants")
    _, err = quiet(gen.main, ["hot10m", "--one-variant", "--variants", "zstd", "--test-tasks", "1000", "--out", out])
    if not check(err is None, "--one-variant zstd failed: %s" % err):
        return
    root = os.path.join(out, "hot10m")
    check(sorted(os.listdir(root)) == ["expected.json", "manifest.json", "zstd"],
          "--one-variant zstd wrote %s" % sorted(os.listdir(root)))
    m = json.load(open(os.path.join(root, "manifest.json")))
    check([o["variant"] for o in m["outputs"]] == ["zstd"], "manifest lists %s" % [o["variant"] for o in m["outputs"]])
    # The harness deletes a variant after its cells; the next keeps its record.
    shutil.rmtree(os.path.join(root, "zstd"))
    _, err = quiet(gen.main, ["hot10m", "--one-variant", "--variants", "plain", "--test-tasks", "1000", "--out", out])
    if not check(err is None, "--one-variant plain failed: %s" % err):
        return
    check(sorted(os.listdir(root)) == ["expected.json", "manifest.json", "plain"],
          "the second --one-variant run wrote %s" % sorted(os.listdir(root)))
    m = json.load(open(os.path.join(root, "manifest.json")))
    check([o["variant"] for o in m["outputs"]] == ["plain", "zstd"],
          "manifest after two single-variant runs lists %s" % [o["variant"] for o in m["outputs"]])
    sha = m["counts"]["decoded_sha256"]
    check(all(o["decodes_to_stream_sha256"] == sha for o in m["outputs"]), "kept entries describe another stream")


def test_zstd21(tmp):
    print("n100k zstd21 at 1,000 attempts")
    m, err = quiet(gen.generate, "n100k", tmp, ["plain", "zstd21"], True, tasks=1_000)
    if not check(err is None, "n100k zstd21 refused: %s" % err):
        return
    o = output(m, "zstd21")
    if not check(len(o) == 1, "no zstd21 output"):
        return
    o = o[0]
    check(o.get("zstd_level") == 21, "zstd21 records level %s" % o.get("zstd_level"))
    f = o["files"][0]
    path = os.path.join(BENCH, f["path"])
    check(f["path"].endswith(os.path.join("zstd21", m["app_id"] + ".zstd")), "zstd21 path is %s" % f["path"])
    data, windows = decode_all(path)
    plain = open(plain_path(tmp, m), "rb").read()
    check(data == plain, "zstd21 does not decode to the plain stream")
    check(hashlib.sha256(data).hexdigest() == m["counts"]["decoded_sha256"], "zstd21 decodes to another digest")
    check(len(windows) == f["frames"] and len(windows) > 1, "zstd21 has %d frames, manifest %d" % (len(windows), f["frames"]))
    check(max(windows) == 64 << 20, "zstd21's largest window is %d bytes, want 64 MiB" % max(windows))
    check(f["bytes"] == os.path.getsize(path) and f["sha256"] == sha_file(path), "zstd21 manifest entry is wrong")


def test_smoke_unchanged(tmp):
    print("smoke still matches its committed manifest")
    m, err = quiet(gen.generate, "smoke", tmp, ["plain"], True)
    if not check(err is None, "smoke refused: %s" % err):
        return
    want = json.load(open(os.path.join(MANIFESTS, "smoke.json")))
    check(m["counts"]["decoded_sha256"] == want["counts"]["decoded_sha256"],
          "smoke decodes to %s, committed %s" % (m["counts"]["decoded_sha256"], want["counts"]["decoded_sha256"]))
    check(m["counts"]["decoded_bytes"] == want["counts"]["decoded_bytes"], "smoke's decoded size changed")
    check(m["app_id"] == want["app_id"] and m["rng"] == want["rng"], "smoke's app ID or seed changed")


def main():
    tests = [test_case_table, test_normal_shape, test_hot_shapes, test_free_space_guard,
             test_one_variant, test_zstd21, test_smoke_unchanged]
    with tempfile.TemporaryDirectory(prefix="generate-tests-") as tmp:
        for t in tests:
            try:
                if t is test_case_table:
                    t()
                else:
                    d = os.path.join(tmp, t.__name__)
                    os.makedirs(d)
                    t(d)
                    shutil.rmtree(d)
            except Exception as e:  # a missing hook fails the test, not the run
                check(False, "%s raised %s: %s" % (t.__name__, type(e).__name__, e))
    if FAILURES:
        print("FAIL: %d check(s) failed" % len(FAILURES))
        return 1
    print("PASS: generate.py self-test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
