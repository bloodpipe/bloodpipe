#!/usr/bin/env python3
"""Builds the Zstandard test vectors and their expected outcomes.

Inputs come from two independent producers:
  * zstd-jni 1.5.7-6 through Spark 4.1.0's writer chain (tools/jni/run.sh),
  * the zstd command-line tool (reference libzstd).
Damaged variants are cut at exact structural points found by zframes.py.

Expected values never come from the Blood spike. For each vector:
  fault     the fault the construction is designed to produce,
  decoded   bytes the reference decoder (`zstd -dc`) writes before stopping,
  sha256    digest of those bytes,
  verified  bytes in the longest prefix of whole frames the reference accepts,
  frames    complete standard frames in that prefix.

  intact    plaintext of the undamaged stream the vector was cut from, written to
            PLAIN_DIR/<name>.plain so a checker can require the spike's partial output
            to be an exact prefix of it.

Usage: python3 -I tools/make_vectors.py JNI_DIR OUT_DIR PLAIN_DIR
"""
import hashlib
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zframes  # noqa: E402

ZSTD = "/opt/homebrew/bin/zstd"


def zstd(args, data):
    return subprocess.run([ZSTD] + args, input=data, capture_output=True, check=True).stdout


def ref_decode(data):
    # --memory=64MB applies the brief's 64 MiB window ceiling inside libzstd itself.
    p = subprocess.run([ZSTD, "-dcq", "--memory=64MB"], input=data, capture_output=True)
    return p.stdout, p.returncode == 0


def skippable(size, nibble=7):
    return (0x184D2A50 + nibble).to_bytes(4, "little") + size.to_bytes(4, "little") + bytes(size)


def single_segment(content_size):
    # Single-segment frame (window = content size) declaring `content_size` bytes,
    # followed by a 1-byte raw last block. Must be refused before allocation.
    fhd = (3 << 6) | (1 << 5)  # FCS 8 bytes, single segment, no checksum
    return (zframes.FRAME_MAGIC.to_bytes(4, "little") + bytes([fhd])
            + content_size.to_bytes(8, "little") + (((1 << 3) | 1)).to_bytes(3, "little") + b"x")


def verified_prefix(data):
    frames, _ = zframes.walk(data)
    best_bytes, best_frames = 0, 0
    count = 0
    for f in frames:
        if f.get("partial"):
            break
        if f["kind"] == "zstd":
            count += 1
        out, ok = ref_decode(data[:f["end"]])
        if not ok:
            break
        best_bytes, best_frames = len(out), count
    return best_bytes, best_frames


def main(jni_dir, out_dir, plain_dir):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(plain_dir, exist_ok=True)

    def rd(name):
        with open(os.path.join(jni_dir, name), "rb") as fh:
            return fh.read()

    tiny = rd("jni-tiny.zstd")
    tiny_plain = rd("jni-tiny.json")
    noflush = rd("jni-noflush.zstd")
    noflush_plain = rd("jni-noflush.json")
    empty_frame = rd("jni-empty.zstd")
    cli_check = zstd(["-3", "--check", "-c"], noflush_plain)
    cli_nocheck = zstd(["-1", "--no-check", "-c"], noflush_plain)
    win64 = zstd(["--long=26", "--no-check", "-c"], tiny_plain)  # stdin: size unknown, window kept
    win128 = zstd(["--long=27", "--no-check", "-c"], tiny_plain)
    cli_multi = cli_check + cli_nocheck + tiny + empty_frame

    vectors = [
        # name, bytes, expected fault
        ("jni-tiny", tiny, "null"),
        ("jni-noflush", noflush, "null"),
        ("jni-empty-frame", empty_frame, "null"),
        ("cli-check", cli_check, "null"),
        ("cli-nocheck", cli_nocheck, "null"),
        ("cli-multi", cli_multi, "null"),
        ("skip-lead", skippable(16) + tiny, "null"),
        ("skip-mid", tiny + skippable(0, 0) + cli_check, "null"),
        ("skip-only", skippable(8), "null"),
        ("window-64mib", win64, "null"),
        ("empty-file", b"", "Empty"),
        ("plain-json", tiny_plain, "NotZstd"),
        ("window-128mib", win128, "WindowTooLarge"),
        ("single-segment-1gib", single_segment(1 << 30), "WindowTooLarge"),
        ("single-segment-1tib", single_segment(1 << 40), "OutputLimit|WindowTooLarge"),
        ("cut-mid-block", zframes.cut(noflush, "mid_block"), "TruncatedBlock", noflush),
        ("cut-mid-block-header", zframes.cut(noflush, "mid_block_header"), "TruncatedBlock", noflush),
        ("cut-mid-frame-header", zframes.cut(tiny, "mid_frame_header"), "TruncatedFrameHeader", tiny),
        ("cut-last-frame-raw", zframes.cut(tiny, "mid_block"), "TruncatedBlock", tiny),
        ("cut-no-last-block", zframes.cut(noflush, "missing_last_block"), "MissingFrameEnd", noflush),
        ("cut-no-checksum", zframes.cut(cli_check, "missing_checksum"), "MissingChecksum", cli_check),
        ("cut-skippable", (skippable(100) + tiny)[:20], "TruncatedSkippable", skippable(100) + tiny),
        ("bad-checksum", zframes.cut(cli_check, "bad_checksum"), "ChecksumMismatch", cli_check),
        ("multi-bad-checksum", zframes.cut(tiny + cli_check, "bad_checksum"), "ChecksumMismatch", tiny + cli_check),
        ("garbage-tail", zframes.cut(tiny, "garbage_tail"), "TrailingGarbage", tiny),
        ("short-garbage-tail", zframes.cut(tiny, "short_garbage_tail"), "TrailingGarbage", tiny),
        ("zero-tail", zframes.cut(tiny, "zero_tail"), "TrailingGarbage", tiny),
        ("reserved-block", zframes.cut(tiny, "reserved_block"), "Corrupt", tiny),
        ("corrupt-block-checked", zframes.cut(cli_check, "corrupt_block"), "ChecksumMismatch|Corrupt", cli_check),
        ("corrupt-second-frame", zframes.cut(cli_check + noflush, "corrupt_last_frame"), "Corrupt|undetected",
         cli_check + noflush),
        ("corrupt-block-spark", zframes.cut(noflush, "corrupt_block"), "Corrupt|undetected", noflush),
    ]

    rows = []
    for v in vectors:
        name, data, fault = v[0], v[1], v[2]
        intact = v[3] if len(v) > 3 else data
        with open(os.path.join(out_dir, name + ".zst"), "wb") as fh:
            fh.write(data)
        full, _ = ref_decode(intact)
        with open(os.path.join(plain_dir, name + ".plain"), "wb") as fh:
            fh.write(full)
        out, ok = ref_decode(data)
        verified, frames = verified_prefix(data)
        rows.append("\t".join([name, fault, "ok" if ok else "err", str(len(out)),
                               hashlib.sha256(out).hexdigest(), str(verified), str(frames), str(len(full))]))
    with open(os.path.join(out_dir, "expected.tsv"), "w") as fh:
        fh.write("# name\tfault\treference_exit\tdecoded\tsha256\tverified\tframes\tintact\n")
        fh.write("\n".join(rows) + "\n")
    print("\n".join(rows))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
