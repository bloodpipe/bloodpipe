#!/usr/bin/env python3
"""Source policy of the History Server engine (task T060; constitution I, III; research R5, R16, R20).

- No clock, network, `std.perf` or process-spawning call in shs/, jackson/,
  scala/ or cli/api.blood.
- `@overflow(wrap)` only on the listed hash functions of scala/order.blood.
- `std.json.Pull.with_surrogates` only in source/.
- No `std.json` encoder in shs/ or jackson/.
- No `read_str` in shs/decode.blood (text is read raw, research R5).

Usage:
    python3 -I tests/policy/test_api_policy.py
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

ENGINE_DIRS = ("shs/", "jackson/", "scala/")
FORBIDDEN = [
    (r"\bstd\.sys\.Clock\b", "a clock"),
    (r"\bstd\.time\.(now|Instant\.now|monotonic)\b", "a clock"),
    (r"\bstd\.sys\.Net\b", "the network"),
    (r"\bstd\.perf\b", "std.perf"),
    (r"\bstd\.sys\.Process\b", "a process API"),
    (r"\bstd\.sys\.(command|spawn|spawn_io|run|run_bytes|exec)\b", "a process-spawning API"),
]
WRAP_ALLOWED = {"sc_java_string_hash", "sc_improve", "sc_mix_last", "sc_mix", "sc_avalanche", "sc_seq_hash"}
ENCODER = re.compile(r"\bstd\.json\.(encode|Encoder|Writer|stringify|to_string|write)\b")


def tracked():
    out = subprocess.run(["git", "ls-files", "-z", "--", "*.blood"], cwd=harness.ROOT, stdout=subprocess.PIPE, check=True)
    return [f for f in out.stdout.decode().split("\0") if f and not f.startswith("spikes/")]


def main():
    suite = harness.Suite("test_api_policy")
    files = tracked()
    engine = [f for f in files if f.startswith(ENGINE_DIRS) or f == "cli/api.blood"]
    suite.check("engine files are scanned", len(engine) > 30, len(engine))
    wrapped = set()
    for rel in files:
        with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
            lines = f.read().split("\n")
        for n, line in enumerate(lines, 1):
            code = line.split("//", 1)[0]
            if rel in engine and not rel.endswith("_tests.blood"):
                for pattern, what in FORBIDDEN:
                    if re.search(pattern, code):
                        suite.check("%s:%d uses %s" % (rel, n, what), False, line.strip())
            if re.search(r"@overflow\(\s*wrap\s*\)", code):
                nxt = lines[n] if n < len(lines) else ""
                m = re.search(r"fn (\w+)\(", nxt)
                name = m.group(1) if m else "?"
                suite.check("%s:%d wraps only a listed hash function" % (rel, n),
                            rel == "scala/order.blood" and name in WRAP_ALLOWED, name)
                wrapped.add(name)
            if "with_surrogates" in code:
                suite.check("%s:%d: with_surrogates only in source/" % (rel, n), rel.startswith("source/"), line.strip())
            if rel.startswith(("shs/", "jackson/")) and ENCODER.search(code):
                suite.check("%s:%d: no std.json encoder" % (rel, n), False, line.strip())
            if rel == "shs/decode.blood" and re.search(r"\bread_str\b", code):
                suite.check("shs/decode.blood:%d: no read_str" % n, False, line.strip())
    suite.equal("the wrapping functions are exactly the listed ones", sorted(wrapped), sorted(WRAP_ALLOWED))
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
