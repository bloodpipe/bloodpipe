"""Opt-in fetch of the public event logs and expectation files used by the evaluation.

Usage: python3 -I eval/capture/fetch_public.py [--print-digests]

Downloads each file in eval/cases/public/sources.json from its pinned commit
into the gitignored eval/.out/fetched/, then checks its SHA-256 against the
recorded digest. Nothing fetched here is committed. FX1's fixtures/fetch.py
did not exist when this was written; when it does, prefer it and keep this
list in step with fixtures/MANIFEST.

Exit status: 0 all files present and matching, 1 a digest mismatch, 2 a
network or usage error.
"""

import hashlib
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.dirname(HERE)
SOURCES = os.path.join(EVAL, "cases", "public", "sources.json")
DEST = os.path.join(EVAL, ".out", "fetched")


def main(argv):
    show = "--print-digests" in argv
    spec = json.load(open(SOURCES, encoding="utf-8"))
    bad = 0
    for repo in spec["repositories"]:
        for f in repo["files"]:
            url = "https://raw.githubusercontent.com/%s/%s/%s" % (repo["repo"], repo["commit"], f["path"])
            out = os.path.join(DEST, repo["key"], f["path"])
            os.makedirs(os.path.dirname(out), exist_ok=True)
            if not os.path.exists(out):
                try:
                    with urllib.request.urlopen(url, timeout=60) as r:
                        data = r.read()
                except OSError as e:
                    print("fetch failed: %s: %s" % (url, e), file=sys.stderr)
                    return 2
                with open(out, "wb") as fh:
                    fh.write(data)
            digest = hashlib.sha256(open(out, "rb").read()).hexdigest()
            size = os.path.getsize(out)
            if show:
                print("%s %d %s/%s" % (digest, size, repo["key"], f["path"]))
            if f.get("sha256") and f["sha256"] != digest:
                print("DIGEST MISMATCH: %s/%s" % (repo["key"], f["path"]), file=sys.stderr)
                bad += 1
    print("fetch: %s into %s" % ("ok" if not bad else "%d mismatch(es)" % bad, os.path.relpath(DEST, os.getcwd())))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
