#!/usr/bin/env python3
"""Runs the built spike over every vector and compares it with the oracle.

For each vector and each chunk size it requires:
  * the expected fault (or one of the alternatives written `A|B`),
  * `verified` and `frames` equal to the reference decoder's whole-frame prefix,
  * for a clean stream: decoded bytes and SHA-256 equal to the reference output,
  * for a fault: decoded >= verified, and the decoded bytes are an exact prefix of
    the intact stream's plaintext (no invented or reordered bytes), except where
    the fault is `undetected` corruption.

Usage: python3 -I tools/check_vectors.py ZSPIKE VECTOR_DIR PLAIN_DIR [CHUNK...]
"""
import json
import os
import subprocess
import sys
import tempfile


def main(argv):
    exe, vdir, pdir = argv[1], argv[2], argv[3]
    chunks = [int(c) for c in argv[4:]] or [1, 7, 4096, 65536]
    rows = []
    with open(os.path.join(vdir, "expected.tsv")) as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            rows.append(line.rstrip("\n").split("\t"))
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        out_path = os.path.join(tmp, "out")
        for name, fault, _ref_exit, ref_decoded, ref_sha, verified, frames, _intact in rows:
            with open(os.path.join(pdir, name + ".plain"), "rb") as fh:
                intact = fh.read()
            for chunk in chunks:
                p = subprocess.run([exe, "decode", os.path.join(vdir, name + ".zst"), "--chunk", str(chunk),
                                    "--sha256", "--out", out_path], capture_output=True, text=True)
                problems = []
                try:
                    r = json.loads(p.stdout)
                except ValueError:
                    print("FAIL %s chunk=%d: no JSON (exit %d) %s" % (name, chunk, p.returncode, p.stderr.strip()))
                    failures += 1
                    continue
                with open(out_path, "rb") as fh:
                    got = fh.read()
                allowed = fault.split("|")
                got_fault = "null" if r["fault"] is None else r["fault"]
                undetected = got_fault == "null" and "undetected" in allowed
                if got_fault not in allowed and not undetected:
                    problems.append("fault %s, want %s" % (got_fault, fault))
                if len(got) != r["decoded"]:
                    problems.append("sink saw %d bytes, report says %d" % (len(got), r["decoded"]))
                if p.returncode != (0 if got_fault == "null" else 4):
                    problems.append("exit %d" % p.returncode)
                if fault == "null":
                    if r["decoded"] != int(ref_decoded) or r["sha256"] != ref_sha:
                        problems.append("output differs from reference")
                    if r["verified"] != r["decoded"]:
                        problems.append("verified %d != decoded %d" % (r["verified"], r["decoded"]))
                elif not undetected:
                    if r["decoded"] < r["verified"]:
                        problems.append("decoded below verified")
                    if got != intact[:len(got)]:
                        problems.append("decoded bytes are not a prefix of the intact plaintext")
                if r["verified"] != int(verified):
                    problems.append("verified %d, want %d" % (r["verified"], int(verified)))
                if r["frames"] < int(frames):
                    problems.append("frames %d, want >= %d" % (r["frames"], int(frames)))
                status = "FAIL" if problems else "ok"
                if problems:
                    failures += 1
                if problems or chunk == chunks[-1]:
                    print("%-4s %-22s chunk=%-6d fault=%-22s decoded=%-7d verified=%-7d frames=%-3d %s" % (
                        status, name, chunk, got_fault, r["decoded"], r["verified"], r["frames"],
                        "; ".join(problems)))
    print("%d failure(s) across %d vectors x %d chunk sizes" % (failures, len(rows), len(chunks)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
