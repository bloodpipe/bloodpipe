#!/usr/bin/env python3
"""Run the command blocks of docs/build.md for one platform (slice 004 T052; PUB-05).

A block is walked when the line before its ```sh fence is
`<!-- walk: PLATFORM... -->` naming this platform (macos or linux). Blocks run
in order, each in its own `bash -eu` from the repository root, exactly as
written, so the guide and the check cannot drift. On Linux, `shasum` is
provided by Perl on the runners, as on macOS.

Usage:
    python3 -I tools/docs/walk.py [--platform macos|linux] [--list] [GUIDE]
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def blocks(text, platform):
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        m = re.match(r"<!--\s*walk:\s*([a-z ]+?)\s*-->\s*$", lines[i])
        if m and i + 1 < len(lines) and lines[i + 1].strip() == "```sh":
            j = i + 2
            body = []
            while j < len(lines) and lines[j].strip() != "```":
                body.append(lines[j])
                j += 1
            if platform in m.group(1).split():
                out.append((i + 1, "\n".join(body) + "\n"))
            i = j
        i += 1
    return out


def main(argv):
    platform = "macos" if sys.platform == "darwin" else "linux"
    guide = os.path.join(REPO, "docs", "build.md")
    listing = False
    i = 0
    while i < len(argv):
        if argv[i] == "--platform":
            platform = argv[i + 1]
            i += 1
        elif argv[i] == "--list":
            listing = True
        else:
            guide = argv[i]
        i += 1
    bs = blocks(open(guide).read(), platform)
    if not bs:
        print("no walkthrough blocks for %s in %s" % (platform, guide), file=sys.stderr)
        return 2
    for line, body in bs:
        print("== block at line %d" % line, flush=True)
        if listing:
            sys.stdout.write(body)
            continue
        p = subprocess.run(["bash", "-eu", "-c", body], cwd=REPO)
        if p.returncode:
            print("block at line %d failed with exit %d" % (line, p.returncode), file=sys.stderr)
            return 1
    print("walked %d blocks for %s" % (len(bs), platform))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
