"""Derive the truncated evaluation cases from a captured, complete case.

Usage: python3 -I eval/capture/derive.py

Both derived logs are strict byte prefixes of eval/cases/4.1.4/base, keep
its file name (no .inprogress marker, as when a log is copied mid-write or a
transfer is cut short), and are incomplete by construction:

  cut-mid-line  the first 60 per cent of the bytes, moved back if needed so the
                cut falls inside a record.
  cut-at-line   the same prefix, moved forward to the next line feed, so every
                remaining record is valid JSON and only the tail is missing.

Ground truth comes from the construction alone. The only inspection of the
bytes is locating a line feed.
"""

import hashlib
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.dirname(HERE)
SRC = os.path.join(EVAL, "cases", "4.1.4", "base")


def main():
    truth_src = json.load(open(os.path.join(SRC, "ground-truth.json"), encoding="utf-8"))
    src_rel = truth_src["event_path"]
    data = open(os.path.join(SRC, src_rel), "rb").read()
    src_sha = hashlib.sha256(data).hexdigest()
    cut = int(len(data) * 0.6)
    mid = cut
    while data[mid - 1:mid] == b"\n" or data[mid:mid + 1] == b"\n":
        mid -= 1
    at = data.index(b"\n", cut) + 1
    for name, offset, how in [("cut-mid-line", mid, "inside a record"),
                              ("cut-at-line", at, "just after a line feed")]:
        dest = os.path.join(EVAL, "cases", "derived", name)
        if os.path.exists(dest):
            shutil.rmtree(dest)
        os.makedirs(os.path.join(dest, "events"))
        body = data[:offset]
        with open(os.path.join(dest, src_rel), "wb") as f:
            f.write(body)
        truth = {
            "source": "Construction only: a strict byte prefix of a complete, cleanly stopped capture.",
            "case": name,
            "derived_from": {"case": "4.1.4/base", "event_path": src_rel, "sha256": src_sha, "bytes": len(data)},
            "cut_offset": offset,
            "cut": how,
            "event_path": src_rel,
            "app_id": truth_src["app_id"],
            "facts": {"complete": False},
        }
        with open(os.path.join(dest, "ground-truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, indent=1, sort_keys=True)
            f.write("\n")
        print("%s: %d of %d bytes" % (name, offset, len(data)))


if __name__ == "__main__":
    main()
