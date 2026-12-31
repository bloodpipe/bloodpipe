#!/usr/bin/env python3
"""The slice-001 goldens on single-file ZIP inputs (task T051; API-02, API-10).

Runs tests/api/zipwrap.py's comparison for Stored and Deflate members under
task T050's strict rules, then checks that `/logs` on a ZIP input returns a
ZIP whose one member has the event member's name and bytes, read back with
Python's zipfile. The oracle is the History Server goldens of the plain
inputs (N1 for the archive's modification time, N5 for `/logs`).

Usage:
    python3 -I tests/api/test_zip_input.py [ID-or-glob ...]
"""

import fnmatch
import io
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import zipwrap  # noqa: E402


def main(argv):
    lib.binary()
    ids = lib.golden_ids()
    if argv:
        ids = [i for i in ids if any(fnmatch.fnmatch(i, g) for g in argv)]
    failed = 0
    for method in ("stored", "deflate"):
        outcomes, skipped = zipwrap.run(ids, method)
        s = lib.summarise(outcomes)
        print("%s: %d responses, exact %d (%.2f%%), strict failures %d, skipped %d"
              % (method, s["responses"], s["exact"], 100 * s["exact_share"], len(s["failures"]), len(skipped)))
        for o, why in s["failures"][:20]:
            print("FAIL %s %s: %s" % (o.input_id, o.path, why))
        failed += len(s["failures"]) + len(skipped)
    check = lib._check_module()
    for input_id in ids:
        man, resp, _blob = check.load_golden(os.path.join(lib.COMMITTED, input_id))
        logdir, err = check.stage(man)
        if err or not man["load"]["listed"]:
            continue
        log = os.path.join(logdir, man["staged_log_directory"][0]["name"])
        app = man["load"]["listed_app_ids"][0]
        with open(log, "rb") as f:
            data = f.read()
        for method in ("stored", "deflate"):
            z = zipwrap.build_zip(log, method)
            r = lib.api([z, "/applications/%s/logs" % app])
            try:
                got = zipfile.ZipFile(io.BytesIO(r.out))
                names = got.namelist()
                ok = r.code == 0 and got.testzip() is None and names == [os.path.basename(log)] and got.read(names[0]) == data
            except zipfile.BadZipFile:
                ok = False
            if not ok:
                failed += 1
                print("FAIL %s %s /logs: %r" % (input_id, method, r))
    if failed:
        return 1
    print("ok every response matches on ZIP inputs, and /logs gives the member back")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
