#!/usr/bin/env python3
"""Writes the synthetic codec vectors and their expected outcomes (task T002).

Every encoder here is written from the format's published description and
shares no code with Bloodpipe: a Zstandard frame writer that emits raw and RLE
blocks (RFC 8878), gzip from Python's standard library, lz4-java's
`LZ4BlockOutputStream` framing with raw and literal-only LZ4 blocks and an
XXHash32 written from its specification, snappy-java's `SnappyOutputStream`
framing with literal-only raw Snappy blocks, and compress-lzf's chunk framing
(types 0 and 1). Each codec gets clean streams and damaged variants cut or
corrupted at a known structural point.

Outputs, under `codec/vectors/`:

* `<codec>/<name>.<ext>`: the stream;
* `plain/<id>.jsonl`: the plaintexts the streams encode;
* `expected.tsv`: one row per vector:
  `codec  name  class  decoded_min  decoded_max  plain`, where `class` is
  `clean`, `truncated`, `corrupt`, `limit` or `unsupported`; a decoder must
  emit between `decoded_min` and `decoded_max` bytes, and those bytes must be
  a prefix of `plain`'s. For a clean vector both bounds are the plaintext's
  length. The minimum counts the bytes of every complete block before the
  damage, which any streaming decoder has seen whole; the maximum adds the
  bytes a decoder may stream from a block it has not finished.

`--check` writes everything to a temporary directory and fails unless every
file is byte-identical to the committed one.

Usage:
    python3 -I tests/codec/make_vectors.py
    python3 -I tests/codec/make_vectors.py --check
"""

import filecmp
import gzip
import io
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "codec", "vectors")

MIB = 1 << 20


# ---------------------------------------------------------------- plaintexts

def plaintext(lines, width):
    """Deterministic JSON Lines text: `lines` records padded to about `width` bytes."""
    out = bytearray()
    for i in range(lines):
        body = '{"Event":"SparkListenerTaskEnd","Stage ID":%d,"Pad":"' % (i % 7)
        pad = "abcdefghijklmnopqrstuvwxyz0123456789"[i % 36] * max(0, width - len(body) - 3)
        out += (body + pad + '"}\n').encode("ascii")
    return bytes(out)


PLAINS = {
    "small": plaintext(40, 120),
    "medium": plaintext(160, 200),
}


# ---------------------------------------------------------------- Zstandard (RFC 8878)

ZSTD_MAGIC = 0xFD2FB528


def zstd_frame_header(window_exponent=9, dict_id=None):
    # Frame_Header_Descriptor: no content size, no single segment, no checksum.
    fhd = 0
    tail = b""
    if dict_id is not None:
        fhd |= 1  # Dictionary_ID_flag = 1: a one-byte dictionary ID
        tail = bytes([dict_id])
    window_descriptor = window_exponent << 3  # mantissa 0: window = 2^(10 + exponent)
    return struct.pack("<I", ZSTD_MAGIC) + bytes([fhd, window_descriptor]) + tail


def zstd_block_header(last, kind, size):
    v = (1 if last else 0) | (kind << 1) | (size << 3)
    return v.to_bytes(3, "little")


def zstd_frame(data, block=1000, rle_runs=False, window_exponent=9):
    """One frame of raw blocks (and RLE blocks for runs of one byte, when asked).

    Returns the frame and the list of (end offset in the frame, plaintext bytes
    emitted once that block is complete)."""
    out = bytearray(zstd_frame_header(window_exponent))
    marks = []
    pieces = []
    i = 0
    while i < len(data):
        if rle_runs:
            j = i
            while j < len(data) and j - i < block and data[j] == data[i]:
                j += 1
            if j - i >= 8:
                pieces.append(("rle", data[i:j]))
                i = j
                continue
        pieces.append(("raw", data[i:i + block]))
        i += block
    if not pieces:
        pieces.append(("raw", b""))
    emitted = 0
    for k, (kind, chunk) in enumerate(pieces):
        last = k == len(pieces) - 1
        if kind == "rle":
            out += zstd_block_header(last, 1, len(chunk)) + chunk[:1]
        else:
            out += zstd_block_header(last, 0, len(chunk)) + chunk
        emitted += len(chunk)
        marks.append((len(out), emitted))
    return bytes(out), marks


def zstd_vectors():
    small, medium = PLAINS["small"], PLAINS["medium"]
    a, a_marks = zstd_frame(small, block=1000)
    b, _ = zstd_frame(medium, block=4000, rle_runs=True)
    two = a + b
    one_line = b"".join(zstd_frame(line + b"\n", block=1000)[0] for line in small.split(b"\n")[:-1])
    v = []
    v.append(("frames", two, "clean", len(small + medium), len(small + medium), "small+medium"))
    v.append(("frame-per-line", one_line, "clean", len(small), len(small), "small"))
    empty_frame = zstd_frame_header() + zstd_block_header(True, 0, 0)
    v.append(("empty-frame", empty_frame + a, "clean", len(small), len(small), "small"))
    skippable = struct.pack("<II", 0x184D2A53, 5) + b"skip!"
    v.append(("skippable-lead", skippable + a, "clean", len(small), len(small), "small"))
    v.append(("skippable-only", skippable, "clean", 0, 0, "empty"))
    # Truncation at each structural point of frame a (followed by nothing).
    v.append(("empty", b"", "truncated", 0, 0, "small"))
    v.append(("cut-magic", a[:2], "truncated", 0, 0, "small"))
    v.append(("cut-frame-header", a[:5], "truncated", 0, 0, "small"))
    end1, got1 = a_marks[1]
    v.append(("cut-block-header", a[:end1 + 2], "truncated", got1, got1, "small"))
    v.append(("cut-block", a[:end1 + 3 + 10], "truncated", got1, got1 + 10, "small"))
    v.append(("no-last-block", a[:a_marks[-2][0]], "truncated", a_marks[-2][1], a_marks[-2][1], "small"))
    v.append(("cut-second-frame", two[:len(a) + 7], "truncated", len(small), len(small), "small+medium"))
    # Corruption.
    reserved = bytearray(a)
    reserved[a_marks[1][0]] = (reserved[a_marks[1][0]] & 0xF9) | (3 << 1)  # block type 3 is reserved
    v.append(("reserved-block", bytes(reserved), "corrupt", a_marks[1][1], a_marks[1][1], "small"))
    v.append(("trailing-text", a + b"tail", "corrupt", len(small), len(small), "small"))
    v.append(("trailing-zeros", a + bytes(64), "corrupt", len(small), len(small), "small"))
    # Ceilings and unsupported features.
    big_window = zstd_frame_header(window_exponent=17) + zstd_block_header(True, 0, 3) + b"abc"
    v.append(("window-128mib", big_window, "limit", 0, 0, "empty"))
    one_tib = struct.pack("<I", ZSTD_MAGIC) + bytes([(3 << 6) | (1 << 5)]) + (1 << 40).to_bytes(8, "little") \
        + zstd_block_header(True, 0, 1) + b"x"
    v.append(("declared-1tib", one_tib, "limit", 0, 0, "empty"))
    dictionary = zstd_frame_header(dict_id=7) + zstd_block_header(True, 0, 3) + b"abc"
    v.append(("dictionary", dictionary, "unsupported", 0, 0, "empty"))
    return [("zstd", "syn-" + n, d, c, lo, hi, p) for (n, d, c, lo, hi, p) in v]


# ---------------------------------------------------------------- gzip (RFC 1952, standard library)

def gz(data):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=6) as f:
        f.write(data)
    return buf.getvalue()


def gzip_vectors():
    small, medium = PLAINS["small"], PLAINS["medium"]
    a = gz(small)
    b = gz(medium)
    v = []
    v.append(("member", a, "clean", len(small), len(small), "small"))
    v.append(("two-members", a + b, "clean", len(small + medium), len(small + medium), "small+medium"))
    # FNAME and FCOMMENT headers: rebuild the header by hand around the same body.
    body = a[10:]
    hdr = bytes([0x1F, 0x8B, 8, 0x08 | 0x10]) + bytes(4) + bytes([0, 255]) + b"name.json\x00" + b"comment\x00"
    v.append(("named", hdr + body, "clean", len(small), len(small), "small"))
    v.append(("empty", b"", "truncated", 0, 0, "small"))
    v.append(("cut-magic", a[:1], "truncated", 0, 0, "small"))
    v.append(("cut-header", a[:6], "truncated", 0, 0, "small"))
    v.append(("cut-deflate", a[:len(a) // 2], "truncated", 0, len(small), "small"))
    v.append(("cut-trailer", a[:-3], "truncated", 0, len(small), "small"))
    v.append(("cut-second-member", a + b[:len(b) // 2], "truncated", 0, len(small + medium), "small+medium"))
    crc = bytearray(a)
    crc[-8] ^= 0xFF
    v.append(("crc-mismatch", bytes(crc), "corrupt", 0, len(small), "small"))
    size = bytearray(a)
    size[-4] ^= 0x01
    v.append(("size-mismatch", bytes(size), "corrupt", 0, len(small), "small"))
    v.append(("trailing-text", a + b"tail", "corrupt", len(small), len(small), "small"))
    return [("gzip", n, d, c, lo, hi, p) for (n, d, c, lo, hi, p) in v]


# ---------------------------------------------------------------- XXHash32 (from the specification)

P1, P2, P3, P4, P5 = 2654435761, 2246822519, 3266489917, 668265263, 374761393
M32 = 0xFFFFFFFF


def rotl(x, r):
    return ((x << r) | (x >> (32 - r))) & M32


def xxh32(data, seed=0):
    n = len(data)
    i = 0
    if n >= 16:
        v1 = (seed + P1 + P2) & M32
        v2 = (seed + P2) & M32
        v3 = seed & M32
        v4 = (seed - P1) & M32
        while i + 16 <= n:
            lanes = struct.unpack_from("<IIII", data, i)
            v1 = (rotl((v1 + lanes[0] * P2) & M32, 13) * P1) & M32
            v2 = (rotl((v2 + lanes[1] * P2) & M32, 13) * P1) & M32
            v3 = (rotl((v3 + lanes[2] * P2) & M32, 13) * P1) & M32
            v4 = (rotl((v4 + lanes[3] * P2) & M32, 13) * P1) & M32
            i += 16
        h = (rotl(v1, 1) + rotl(v2, 7) + rotl(v3, 12) + rotl(v4, 18)) & M32
    else:
        h = (seed + P5) & M32
    h = (h + n) & M32
    while i + 4 <= n:
        (k,) = struct.unpack_from("<I", data, i)
        h = (rotl((h + k * P3) & M32, 17) * P4) & M32
        i += 4
    while i < n:
        h = (rotl((h + data[i] * P5) & M32, 11) * P1) & M32
        i += 1
    h ^= h >> 15
    h = (h * P2) & M32
    h ^= h >> 13
    h = (h * P3) & M32
    h ^= h >> 16
    return h


# ---------------------------------------------------------------- LZ4 (lz4-java LZ4BlockOutputStream)

LZ4_MAGIC = b"LZ4Block"
LZ4_SEED = 0x9747B28C


def lz4_literals(chunk):
    """An LZ4 block of one literal-only sequence."""
    n = len(chunk)
    if n < 15:
        return bytes([n << 4]) + chunk
    out = bytearray([0xF0])
    rest = n - 15
    while rest >= 255:
        out.append(255)
        rest -= 255
    out.append(rest)
    return bytes(out) + chunk


def lz4_header(method, level, clen, dlen, check):
    return LZ4_MAGIC + bytes([method | level]) + struct.pack("<III", clen, dlen, check)


def lz4_stream(data, level=0, compressed=False, end=True):
    block = 1 << (10 + level)
    out = bytearray()
    marks = []
    emitted = 0
    for i in range(0, len(data), block):
        chunk = data[i:i + block]
        check = xxh32(chunk, LZ4_SEED) & 0x0FFFFFFF
        if compressed:
            payload = lz4_literals(chunk)
            out += lz4_header(0x20, level, len(payload), len(chunk), check) + payload
        else:
            out += lz4_header(0x10, level, len(chunk), len(chunk), check) + chunk
        emitted += len(chunk)
        marks.append((len(out), emitted))
    if end:
        out += lz4_header(0x10, level, 0, 0, 0)
    return bytes(out), marks


def lz4_vectors():
    small, medium = PLAINS["small"], PLAINS["medium"]
    raw, marks = lz4_stream(small)
    lit, _ = lz4_stream(medium, level=2, compressed=True)
    v = []
    v.append(("raw", raw, "clean", len(small), len(small), "small"))
    v.append(("literals", lit, "clean", len(medium), len(medium), "medium"))
    v.append(("concatenated", raw + lit, "clean", len(small + medium), len(small + medium), "small+medium"))
    v.append(("empty-stream", lz4_header(0x10, 0, 0, 0, 0), "clean", 0, 0, "empty"))
    v.append(("empty", b"", "truncated", 0, 0, "small"))
    v.append(("cut-magic", raw[:5], "truncated", 0, 0, "small"))
    v.append(("cut-header", raw[:marks[0][0] + 12], "truncated", marks[0][1], marks[0][1], "small"))
    v.append(("cut-block", raw[:marks[1][0] + 21 + 7], "truncated", marks[1][1], marks[1][1], "small"))
    v.append(("no-end-block", lz4_stream(small, end=False)[0], "truncated", len(small), len(small), "small"))
    bad = bytearray(raw)
    bad[marks[1][0] + 17] ^= 0x01  # the checksum of block 3
    v.append(("checksum-mismatch", bytes(bad), "corrupt", marks[1][1], marks[1][1], "small"))
    flip = bytearray(raw)
    flip[marks[0][0] + 21 + 3] ^= 0x01  # a byte inside block 2, caught by its checksum
    v.append(("flipped-byte", bytes(flip), "corrupt", marks[0][1], marks[0][1], "small"))
    method = bytearray(raw)
    method[marks[0][0] + 8] = 0x30  # an unknown compression method
    v.append(("bad-method", bytes(method), "corrupt", marks[0][1], marks[0][1], "small"))
    magic = bytearray(raw)
    magic[marks[0][0]] = ord("X")
    v.append(("bad-magic", bytes(magic), "corrupt", marks[0][1], marks[0][1], "small"))
    v.append(("trailing-text", raw + b"tail", "corrupt", len(small), len(small), "small"))
    huge = lz4_header(0x10, 15, 3, 65 * MIB, 0) + b"abc"
    v.append(("block-above-64mib", huge, "limit", 0, 0, "empty"))
    return [("lz4", n, d, c, lo, hi, p) for (n, d, c, lo, hi, p) in v]


# ---------------------------------------------------------------- Snappy (snappy-java SnappyOutputStream)

SNAPPY_HEADER = b"\x82SNAPPY\x00" + struct.pack(">ii", 1, 1)


def varint(n):
    out = bytearray()
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def snappy_literals(chunk):
    out = bytearray(varint(len(chunk)))
    i = 0
    while i < len(chunk):
        piece = chunk[i:i + 60]
        out.append((len(piece) - 1) << 2)
        out += piece
        i += 60
    return bytes(out)


def snappy_stream(data, chunk=1000, header=True):
    out = bytearray(SNAPPY_HEADER if header else b"")
    marks = []
    emitted = 0
    for i in range(0, len(data), chunk):
        raw = snappy_literals(data[i:i + chunk])
        out += struct.pack(">I", len(raw)) + raw
        emitted += len(data[i:i + chunk])
        marks.append((len(out), emitted))
    return bytes(out), marks


def snappy_vectors():
    small, medium = PLAINS["small"], PLAINS["medium"]
    s, marks = snappy_stream(small)
    m, _ = snappy_stream(medium, chunk=4000)
    v = []
    v.append(("stream", s, "clean", len(small), len(small), "small"))
    v.append(("repeated-header", s + m, "clean", len(small + medium), len(small + medium), "small+medium"))
    v.append(("header-only", SNAPPY_HEADER, "clean", 0, 0, "empty"))
    v.append(("empty", b"", "truncated", 0, 0, "small"))
    v.append(("cut-header", s[:10], "truncated", 0, 0, "small"))
    v.append(("cut-length", s[:marks[0][0] + 2], "truncated", marks[0][1], marks[0][1], "small"))
    v.append(("cut-chunk", s[:marks[0][0] + 4 + 30], "truncated", marks[0][1], marks[0][1], "small"))
    bad = bytearray(s)
    # Turn the first literal tag of chunk 2 into a copy with offset 0.
    at = marks[0][0] + 4 + len(varint(1000))
    bad[at] = 0x01
    bad[at + 1] = 0x00
    v.append(("bad-copy", bytes(bad), "corrupt", marks[0][1], marks[0][1], "small"))
    short = bytearray(s)
    # Declare one more decoded byte than chunk 2 holds.
    at = marks[0][0] + 4
    short[at:at + len(varint(1000))] = varint(1001)
    v.append(("length-mismatch", bytes(short), "corrupt", marks[0][1], marks[0][1], "small"))
    huge = SNAPPY_HEADER + struct.pack(">I", 6) + varint(65 * MIB) + b"\x00x"
    v.append(("block-above-64mib", huge, "limit", 0, 0, "empty"))
    return [("snappy", n, d, c, lo, hi, p) for (n, d, c, lo, hi, p) in v]


# ---------------------------------------------------------------- LZF (compress-lzf chunks)

def lzf_literals(chunk):
    out = bytearray()
    for i in range(0, len(chunk), 32):
        piece = chunk[i:i + 32]
        out.append(len(piece) - 1)
        out += piece
    return bytes(out)


def lzf_stream(data, chunk=1000, compressed=False):
    out = bytearray()
    marks = []
    emitted = 0
    for i in range(0, len(data), chunk):
        piece = data[i:i + chunk]
        if compressed:
            payload = lzf_literals(piece)
            out += b"ZV\x01" + struct.pack(">HH", len(payload), len(piece)) + payload
        else:
            out += b"ZV\x00" + struct.pack(">H", len(piece)) + piece
        emitted += len(piece)
        marks.append((len(out), emitted))
    return bytes(out), marks


def lzf_vectors():
    small, medium = PLAINS["small"], PLAINS["medium"]
    s, marks = lzf_stream(small)
    c, cmarks = lzf_stream(medium, chunk=3000, compressed=True)
    v = []
    v.append(("stored", s, "clean", len(small), len(small), "small"))
    v.append(("literals", c, "clean", len(medium), len(medium), "medium"))
    v.append(("empty", b"", "truncated", 0, 0, "small"))
    v.append(("cut-signature", s[:1], "truncated", 0, 0, "small"))
    v.append(("cut-header", s[:marks[0][0] + 3], "truncated", marks[0][1], marks[0][1], "small"))
    v.append(("cut-chunk", s[:marks[0][0] + 5 + 9], "truncated", marks[0][1], marks[0][1], "small"))
    v.append(("cut-compressed", c[:cmarks[0][0] + 7 + 9], "truncated", cmarks[0][1], cmarks[0][1], "medium"))
    kind = bytearray(s)
    kind[marks[0][0] + 2] = 7
    v.append(("bad-type", bytes(kind), "corrupt", marks[0][1], marks[0][1], "small"))
    sig = bytearray(s)
    sig[marks[0][0]] = ord("Q")
    v.append(("bad-signature", bytes(sig), "corrupt", marks[0][1], marks[0][1], "small"))
    ref = bytearray(c)
    # A back reference before the start of chunk 1's output.
    at = 7
    ref[at] = (1 << 5) | 0x1F
    ref[at + 1] = 0xFF
    v.append(("bad-reference", bytes(ref), "corrupt", 0, 0, "medium"))
    mism = bytearray(c)
    struct.pack_into(">H", mism, 5, cmarks[0][1] + 1)
    v.append(("length-mismatch", bytes(mism), "corrupt", 0, 0, "medium"))
    return [("lzf", n, d, c2, lo, hi, p) for (n, d, c2, lo, hi, p) in v]


EXT = {"zstd": "zst", "gzip": "gz", "lz4": "lz4", "snappy": "snappy", "lzf": "lzf"}


def plain_bytes(name):
    if name == "empty":
        return b""
    return b"".join(PLAINS[p] for p in name.split("+"))


def write_all(out):
    rows = []
    vectors = zstd_vectors() + gzip_vectors() + lz4_vectors() + snappy_vectors() + lzf_vectors()
    os.makedirs(os.path.join(out, "plain"), exist_ok=True)
    plains = set()
    for codec, name, data, cls, lo, hi, plain in vectors:
        d = os.path.join(out, codec)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "%s.%s" % (name, EXT[codec])), "wb") as f:
            f.write(data)
        full = plain_bytes(plain)
        assert lo <= hi <= len(full), (codec, name)
        plains.add(plain)
        rows.append("%s\t%s\t%s\t%d\t%d\t%s" % (codec, name, cls, lo, hi, plain))
    for p in sorted(plains):
        with open(os.path.join(out, "plain", p + ".jsonl"), "wb") as f:
            f.write(plain_bytes(p))
    with open(os.path.join(out, "expected.tsv"), "w") as f:
        f.write("# codec\tname\tclass\tdecoded_min\tdecoded_max\tplain\n")
        f.write("\n".join(rows) + "\n")
    return vectors


def self_check():
    # The XXHash32 reference values published with the algorithm.
    assert xxh32(b"", 0) == 0x02CC5D05
    assert xxh32(b"", 1) == 0x0B2CB792
    assert xxh32(b"abc", 0) == 0x32D153FF
    assert xxh32(b"Nobody inspects the spammish repetition", 0) == 0xE2293B2F


def main(argv):
    self_check()
    if argv == ["--check"]:
        with tempfile.TemporaryDirectory() as tmp:
            write_all(tmp)
            bad = []
            for dp, _, fs in os.walk(tmp):
                for f in fs:
                    rel = os.path.relpath(os.path.join(dp, f), tmp)
                    mine = os.path.join(OUT, rel)
                    if not os.path.exists(mine) or not filecmp.cmp(os.path.join(dp, f), mine, shallow=False):
                        bad.append(rel)
            if bad:
                print("differs from the committed vectors: %s" % ", ".join(sorted(bad)))
                return 1
            print("codec vectors: identical")
            return 0
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    vectors = write_all(OUT)
    print("wrote %d codec vectors" % len(vectors))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
