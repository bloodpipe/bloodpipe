#!/usr/bin/env python3
"""Source policy for `serve`: no outbound network, no processes, no FFI.

Usage: python3 -I policy.py [DIR]    exit 0 when the package complies.

Capabilities cannot say this alone: `.Net` admits `connect`, and `.Process`
is needed only because `std.sys.Signals.Live` carries it. The guards are two
layers in guard.blood (InboundOnly, NoSpawn) that main.blood provides around
everything it runs. This check keeps them the only way in:

  1. package.blood: caps exactly [.Env, .Stdio, .Net, .Fs, .Clock, .Process],
     no deps, no ffi, no grants.
  2. Outside tests, no source names an outbound or process operation, a host
     layer that would bypass the guards, FFI, DNS, HTTP or TLS clients. The
     guard layer may name the operations it refuses, inside `fail` bodies only.
  3. main.blood provides exactly `{ InboundOnly, NoSpawn }`, and nothing else
     outside tests has a `provide`.
"""

import os
import re
import sys

ALLOWED_CAPS = {".Env", ".Stdio", ".Net", ".Fs", ".Clock", ".Process"}

FORBIDDEN = [
    (r"\bconnect\w*\s*\(", "outbound connect"),
    (r"\bsend_to\s*\(", "datagram send"),
    (r"\bjoin_multicast", "multicast"),
    (r"\bset_broadcast", "broadcast"),
    (r"std\.sys\.Net\.(socket|bind)\b", "raw socket or bind"),
    (r"std\.sys\.Net\.Live|std\.sys\.Host\b|SystemProcess|std\.sys\.Process\.Live", "a host layer that bypasses the guards"),
    (r"std\.sys\.(run\w*|spawn\w*|command)\b|std\.sys\.Process\.", "running a program"),
    (r"std\.sys\.IoChild|std\.sys\.Command\b", "child processes"),
    (r"std\.os\.Libc|@c_fn|\bextern\s+service|\bffi\b", "FFI"),
    (r"\bDns\b|from_dns|HostLookup|getaddrinfo", "name resolution"),
    (r"\bhttp\.|\btls\.|ClientRequest|ClientFetch", "an HTTP or TLS client"),
    (r"unspecified(_v6)?\s*\(|ANY_ADDR|0\.0\.0\.0", "a wildcard address"),
]


def strip_comments(text):
    out = []
    for line in text.splitlines():
        i = line.find("//")
        out.append(line if i < 0 else line[:i])
    return out


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    problems = []

    pkg = open(os.path.join(root, "package.blood")).read()
    m = re.search(r"caps:\s*\[([^\]]*)\]", pkg)
    caps = {c.strip() for c in m.group(1).split(",") if c.strip()} if m else None
    if caps != ALLOWED_CAPS:
        problems.append("package.blood: caps %s, want %s" % (sorted(caps or []), sorted(ALLOWED_CAPS)))
    for word in ("deps:", "ffi:", "grants:", "allow_ffi", "test_deps:"):
        if word in pkg and not re.search(re.escape(word) + r"\s*\[\s*\]", pkg):
            problems.append("package.blood: %s must be absent or empty" % word)

    sources = sorted(f for f in os.listdir(root) if f.endswith(".blood") and not f.endswith("_tests.blood") and f != "package.blood")
    for name in sources:
        lines = strip_comments(open(os.path.join(root, name)).read())
        in_guard_fail = False
        for n, line in enumerate(lines, 1):
            if name == "guard.blood":
                # Refused operations may be named in their own `fn` line; bodies may only fail.
                if re.match(r"\s*fn \w+\(", line):
                    continue
                if line.strip().startswith("fail ") or line.strip() in ("}", "..", ""):
                    continue
            for pat, why in FORBIDDEN:
                if re.search(pat, line):
                    problems.append("%s:%d: %s: %s" % (name, n, why, line.strip()))
            if "provide {" in line:
                if name != "main.blood" or line.strip() != "provide { InboundOnly, NoSpawn } {":
                    problems.append("%s:%d: only main may provide, and only the guards: %s" % (name, n, line.strip()))
    main_src = "\n".join(strip_comments(open(os.path.join(root, "main.blood")).read()))
    if "provide { InboundOnly, NoSpawn } {" not in main_src:
        problems.append("main.blood: the guards are not provided")

    for p in problems:
        print("policy: " + p)
    print("policy: %s (%d source files)" % ("ok" if not problems else "%d problem(s)" % len(problems), len(sources)))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
