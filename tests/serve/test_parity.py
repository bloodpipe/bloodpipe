#!/usr/bin/env python3
"""`serve` over HTTP against the History Server goldens (001c task T024;
SO-08, SRV-04, SRV-05; constitution VI).

For every committed slice-001 golden input (`eval-*`, `fx1-*-plain`,
`fx1-*-abrupt-plain`), one `serve` is started on its staged input and every
request of its responses.jsonl is sent with the goldens' own request headers
(`Connection: close` among them). Each answer must have the History Server's
status, its header names and values in order apart from `Date`
(`Content-Length` compared only where the body is compared byte for byte),
and its body after only the documented normalisations; Jetty's HTML pages are
compared byte for byte apart from the servlet name. The single-file ZIP of
each input is served and compared the same way, against the same golden.

Consistency check, not an oracle: for a fixed sample of requests (every
`--api-every`th, default 20), the body equals `bloodpipe api`'s stdout for the
same request without its trailing LF.

The whole run is repeated under `LC_ALL=C TZ=UTC` and
`LC_ALL=hu_HU.UTF-8 TZ=Pacific/Kiritimati`.

Usage:
    python3 -I tests/serve/test_parity.py [--quick] [--no-zip] [--api-every N] [--root DIR] [ID-or-glob ...]
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

SLICE_001 = ["eval-*", "fx1-*-plain", "fx1-*-abrupt-plain"]
LOCALES = [{"LC_ALL": "C", "TZ": "UTC"}, {"LC_ALL": "hu_HU.UTF-8", "TZ": "Pacific/Kiritimati"}]


def zipwrap():
    sys.path.insert(0, os.path.join(H.TESTS, "api"))
    import zipwrap as Z  # noqa: E402  (tests/api/zipwrap.py: build_zip, build_set_zip)
    return Z


def zip_paths(man, logdir):
    Z = zipwrap()
    out = []
    for e in man["staged_log_directory"]:
        p = os.path.join(logdir, e["name"])
        out.append(Z.build_set_zip(p, "stored") if os.path.isdir(p) else Z.build_zip(p, "stored"))
    return out


def api_checker(every):
    counter = {"n": 0}

    def check(ent, body, logdir):
        counter["n"] += 1
        if counter["n"] % every:
            return None
        if ent["path"].endswith("/logs") or ent["status"] in (404, 500) and not body.startswith(b"no such"):
            return None
        entries = os.listdir(logdir)
        if len(entries) != 1:
            return None
        p = subprocess.run([H.binary(), "api", os.path.join(logdir, entries[0]), ent["path"]],
                           capture_output=True, env=H.base_env(), timeout=600)
        out = p.stdout[:-1] if p.stdout.endswith(b"\n") else p.stdout
        if b"<html" in body[:10]:
            return None
        if out != body:
            return "consistency check: serve's body differs from api's stdout (%d vs %d bytes)" % (len(body), len(out))
        return None
    return check


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="one input, one locale")
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--api-every", type=int, default=20)
    ap.add_argument("--root", default=H.COMMITTED)
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args(argv)
    suite = H.Suite("test_parity")
    ids = H.golden_ids(a.ids or SLICE_001, root=a.root)
    suite.check("golden inputs found", bool(ids), a.ids or SLICE_001)
    locales = LOCALES[:1] if a.quick else LOCALES
    if a.quick:
        ids = ids[:1]
    total = {"responses": 0, "exact": 0, "normalised": 0}
    for loc in locales:
        env = H.base_env(loc)
        for iid in ids:
            variants = [("file", None)] + ([] if a.no_zip else [("zip", zip_paths)])
            for label, hook in variants:
                counts, problems = H.parity(iid, root=a.root, env=env, zip_hook=hook,
                                            api_check=api_checker(a.api_every) if label == "file" and loc is locales[0] else None)
                for k in total:
                    total[k] += counts[k]
                print("%-10s %-44s %-4s %5d responses  exact %5d  normalised %4d  problems %d" % (
                    loc["TZ"], iid, label, counts["responses"], counts["exact"], counts["normalised"], len(problems)),
                    flush=True)
                for path, probs in problems[:5]:
                    print("    %s\n        %s" % (path, "; ".join(probs)[:600]))
                suite.check("%s %s %s: every answer equals its golden" % (loc["TZ"], iid, label), not problems,
                            "%d problems" % len(problems))
    print("TOTAL %d responses: exact %d, normalised %d" % (total["responses"], total["exact"], total["normalised"]))
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
