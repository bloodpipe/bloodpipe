"""Inputs for slice 002's vectors (tasks T022 and T023): rolling directories,
ZIPs of sets, and compressed forms of baseline B.

Layout only: this module computes no expectation. Every compressed stream is
written by the small encoders below from the formats' descriptions (RFC 8878
for Zstandard frames of raw blocks, RFC 1952 through `zlib` for gzip,
lz4-java, snappy-java and compress-lzf framings with literal-only blocks).
Symbolic links and FIFOs cannot be committed; tests/inputs/make_sets.py adds
them at test time.
"""

import struct
import zlib

APP = "app-synthetic-0001"
SET = "eventlog_v2_" + APP
STATUS = "appstatus_" + APP
PARTIAL_23 = b'{"Event":"SparkListenerJobStart","Job ID":5,'  # truncated-last's partial line


def ev(index, suffix=""):
    return "events_%s_%s%s" % (index, APP, suffix)


# ---------------------------------------------------------------- encoders

def zstd_header():
    # Magic; descriptor 00 (no content size, no single segment, no checksum,
    # no dictionary); window descriptor 0x48 (512 KiB).
    return b"\x28\xb5\x2f\xfd\x00\x48"


def zstd_block(data, last, kind=0):
    return ((1 if last else 0) | (kind << 1) | (len(data) << 3)).to_bytes(3, "little") + data


def zstd_frame(data, block=1000, last=True):
    """One frame of raw blocks; `last` False leaves the frame unfinished."""
    pieces = [data[i:i + block] for i in range(0, len(data), block)] or [b""]
    out = bytearray(zstd_header())
    for k, piece in enumerate(pieces):
        out += zstd_block(piece, last and k == len(pieces) - 1)
    return bytes(out)


def gz(data):
    c = zlib.compressobj(6, zlib.DEFLATED, 31)
    body = c.compress(data) + c.flush()
    return body[:4] + b"\x00\x00\x00\x00" + body[8:9] + b"\xff" + body[10:]


def gz_cut(data):
    """gzip of `data` up to a full flush, with no final block or trailer."""
    c = zlib.compressobj(6, zlib.DEFLATED, 31)
    body = c.compress(data) + c.flush(zlib.Z_FULL_FLUSH)
    return body[:4] + b"\x00\x00\x00\x00" + body[8:9] + b"\xff" + body[10:]


P1, P2, P3, P4, P5 = 2654435761, 2246822519, 3266489917, 668265263, 374761393
M32 = 0xFFFFFFFF


def _rotl(x, r):
    return ((x << r) | (x >> (32 - r))) & M32


def xxh32(data, seed):
    n, i = len(data), 0
    if n >= 16:
        v = [(seed + P1 + P2) & M32, (seed + P2) & M32, seed & M32, (seed - P1) & M32]
        while i + 16 <= n:
            for k in range(4):
                (lane,) = struct.unpack_from("<I", data, i + 4 * k)
                v[k] = (_rotl((v[k] + lane * P2) & M32, 13) * P1) & M32
            i += 16
        h = (_rotl(v[0], 1) + _rotl(v[1], 7) + _rotl(v[2], 12) + _rotl(v[3], 18)) & M32
    else:
        h = (seed + P5) & M32
    h = (h + n) & M32
    while i + 4 <= n:
        (k,) = struct.unpack_from("<I", data, i)
        h = (_rotl((h + k * P3) & M32, 17) * P4) & M32
        i += 4
    while i < n:
        h = (_rotl((h + data[i] * P5) & M32, 11) * P1) & M32
        i += 1
    h ^= h >> 15
    h = (h * P2) & M32
    h ^= h >> 13
    h = (h * P3) & M32
    h ^= h >> 16
    return h


def lz4_block(chunk, level=6, check=None):
    if check is None:
        check = xxh32(chunk, 0x9747B28C) & 0x0FFFFFFF
    return b"LZ4Block" + bytes([0x10 | level]) + struct.pack("<III", len(chunk), len(chunk), check) + chunk


def lz4_end(level=6):
    return b"LZ4Block" + bytes([0x10 | level]) + struct.pack("<III", 0, 0, 0)


def lz4(data, level=6):
    size = 1 << (10 + level)
    return b"".join(lz4_block(data[i:i + size], level) for i in range(0, len(data), size)) + lz4_end(level)


def snappy(data, chunk=1000):
    out = bytearray(b"\x82SNAPPY\x00" + struct.pack(">ii", 1, 1))
    for i in range(0, len(data), chunk):
        piece = data[i:i + chunk]
        raw = bytearray()
        n = len(piece)
        while True:
            raw.append((n & 0x7F) | (0x80 if n >= 0x80 else 0))
            n >>= 7
            if n == 0:
                break
        for j in range(0, len(piece), 60):
            lit = piece[j:j + 60]
            raw.append((len(lit) - 1) << 2)
            raw += lit
        out += struct.pack(">I", len(raw)) + raw
    return bytes(out)


def lzf(data, chunk=1000):
    out = bytearray()
    for i in range(0, len(data), chunk):
        piece = data[i:i + chunk]
        out += b"ZV\x00" + struct.pack(">H", len(piece)) + piece
    return bytes(out)


# ---------------------------------------------------------------- vectors

def build(b_lines, lines_to_bytes, app_start, Zip):
    """Every slice 002 input as {relative path: bytes}."""
    B = b_lines()

    def L(a, z):
        return lines_to_bytes(B[a - 1:z])

    allb = L(1, 22)
    other_app = lines_to_bytes([app_start_line(app_start, "app-synthetic-0002")])
    files = {}

    def rolling(name, members, folder=SET):
        for member, data in members.items():
            files["%s/%s/%s" % (name, folder, member)] = data

    rolling("rolling-b3", {ev(1): L(1, 7), ev(2): L(8, 15), ev(3): L(16, 22), STATUS: b""})
    rolling("rolling-gap", {ev(1): L(1, 11), ev(3): L(12, 19), ev(4): L(20, 22), STATUS: b""})
    rolling("rolling-leading-gap", {ev(2): L(1, 11), ev(3): L(12, 22), STATUS: b""})
    rolling("rolling-compacted", {ev(4): other_app, ev(5): other_app, ev(5, ".compact"): L(1, 11),
                                  ev(6): L(12, 19), ev(7): L(20, 22), STATUS: b""})
    rolling("rolling-compacted-gap", {ev(3, ".compact"): L(1, 11), ev(5): L(12, 22), STATUS: b""})
    rolling("rolling-duplicate", {ev(1): L(1, 11), ev(2): L(12, 22), ev(2, "-copy"): L(12, 22), STATUS: b""})
    rolling("rolling-duplicate-compacted", {ev(3, "-a.compact"): L(1, 11), ev(3, "-b.compact"): L(1, 11),
                                            ev(4): L(12, 22), STATUS: b""})
    rolling("rolling-leading-zero", {ev(1): L(1, 11), ev("01"): L(1, 11), ev(2): L(12, 22), STATUS: b""})
    rolling("rolling-two-apps", {ev(1): L(1, 11), ev(2): other_app + L(12, 22), STATUS: b""})
    rolling("rolling-repeat", {ev(1): L(1, 11), ev(2): L(1, 1) + L(12, 22), STATUS: b""})
    rolling("rolling-no-status", {ev(1): allb})
    rolling("rolling-two-status", {ev(1): allb, STATUS: b"", STATUS + ".inprogress": b""})
    rolling("rolling-inprogress", {ev(1): L(1, 11), ev(2): L(12, 22), STATUS + ".inprogress": b""})
    rolling("rolling-stray", {ev(1): allb, STATUS: b"", "notes.txt": b"not an event file\n"})
    rolling("rolling-subdir", {ev(1): allb, STATUS: b"", "sub/notes.txt": b"not an event file\n"})
    rolling("rolling-bad-index", {ev(1): allb, ev("x"): b"", STATUS: b""})
    rolling("rolling-huge-index", {ev(1): allb, ev("9223372036854775808"): b"", STATUS: b""})
    rolling("rolling-max-index", {ev("9223372036854775806"): L(1, 11), ev("9223372036854775807"): L(12, 22),
                                  STATUS: b""})
    rolling("rolling-status-only", {STATUS: b""})
    rolling("rolling-no-final-lf", {ev(1): L(1, 11) + B[11][:40], ev(2): L(12, 22), STATUS: b""})
    v04 = {STATUS: b""}
    pairs = [B[k:k + 2] for k in range(0, 22, 2)]
    for index, pair in zip([1] + list(range(3, 13)), pairs):
        v04[ev(index)] = lines_to_bytes(pair)
    rolling("rolling-v04", v04)
    rolling("rolling-hidden", {ev(1): allb, STATUS: b"", "." + ev(1) + ".crc": b"crc!", ".DS_Store": b"\x00"})
    files["events-isolated/" + ev(3, ".zstd")] = zstd_frame(allb)
    files["dir-single-log/events.d/app.jsonl"] = allb
    files["dir-two-sets/events.d/eventlog_v2_a/events_1_a"] = allb
    files["dir-two-sets/events.d/eventlog_v2_a/appstatus_a"] = b""
    files["dir-two-sets/events.d/eventlog_v2_b/events_1_b"] = allb
    files["dir-two-sets/events.d/eventlog_v2_b/appstatus_b"] = b""

    three = [(ev(1), L(1, 7)), (ev(2), L(8, 15)), (ev(3), L(16, 22)), (STATUS, b"")]
    z = Zip()
    for member, data in three:
        z.add(member, data)
    files["zip-set-root/events.zip"] = z.bytes()
    z = Zip()
    z.add_dir(SET + "/")
    for member, data in reversed(three):
        z.add(SET + "/" + member, data, method=0)
    files["zip-set-folder/events.zip"] = z.bytes()
    z = Zip()
    for folder in ("eventlog_v2_a", "eventlog_v2_b"):
        z.add_dir(folder + "/")
        z.add(folder + "/events_1_a", allb)
        z.add(folder + "/appstatus_a", b"")
    files["zip-two-sets/events.zip"] = z.bytes()
    z = Zip()
    z.add_dir("logs/")
    z.add("logs/" + ev(1), allb)
    z.add("logs/.DS_Store", b"\x00\x00\x00\x01Bud1")
    z.add_dir("__MACOSX/")
    z.add_dir("__MACOSX/logs/")
    z.add("__MACOSX/logs/._" + ev(1), b"\x00\x05\x16\x07")
    z.add("logs/" + STATUS, b"")
    files["zip-macos-set/events.zip"] = z.bytes()
    z = Zip()
    z.add(SET + "/" + ev(1, ".zstd"), zstd_frame(L(1, 11)))
    z.add(SET + "/" + ev(2, ".zstd"), zstd_frame(L(12, 22)), method=0)
    z.add(SET + "/" + STATUS, b"")
    files["zip-set-zstd/events.zip"] = z.bytes()

    # Codecs (task T023).
    files["zstd-b/events.zstd"] = zstd_frame(allb)
    files["zstd-unsuffixed/events"] = zstd_frame(allb)
    files["zstd-zst/events.zst"] = zstd_frame(allb)
    files["gzip-b/events.gz"] = gz(allb)
    files["gzip-members/events.gz"] = gz(L(1, 11)) + gz(L(12, 22))
    files["lz4-b/events.lz4"] = lz4(allb, level=0)
    files["snappy-b/events.snappy"] = snappy(allb)
    files["lzf-b/events.lzf"] = lzf(allb)
    files["zstd-truncated/events.zstd"] = zstd_header() + zstd_block(allb + PARTIAL_23, last=False)
    files["zstd-truncated-early/events.zstd"] = zstd_header() + zstd_block(B[0][:30], last=False)
    files["zstd-corrupt-late/events.zstd"] = (zstd_frame(allb) + zstd_header() + zstd_block(PARTIAL_23, last=False)
                                             + zstd_block(b"x", last=True, kind=3))
    files["zstd-corrupt-early/events.zstd"] = zstd_header() + zstd_block(b"x", last=True, kind=3)
    files["zstd-trailing/events.zstd"] = zstd_frame(allb) + b"tail"
    rolling("zstd-rolling-cut-middle", {ev(1, ".zstd"): zstd_frame(L(1, 21), last=False), ev(2): L(22, 22),
                                        STATUS: b""})
    rolling("zstd-empty-last", {ev(1): allb, ev(2, ".zstd"): b"", STATUS: b""})
    rolling("zstd-empty-middle", {ev(1): L(1, 21), ev(2, ".zstd"): b"", ev(3): L(22, 22), STATUS: b""})
    rolling("zstd-rolling", {ev(1, ".zstd"): zstd_frame(L(1, 7)), ev(2, ".zstd"): zstd_frame(L(8, 15)),
                             ev(3, ".zstd"): zstd_frame(L(16, 22)), STATUS: b""})
    files["zstd-magic-prefix/events.zstd"] = b"\x28\xb5"
    files["codec-conflict-short/events.zstd"] = b"{}\n"
    files["json-suffix/events.json"] = allb
    files["zstd-window/events.zstd"] = (b"\x28\xb5\x2f\xfd\x00" + bytes([17 << 3])
                                       + zstd_block(b"abc", last=True))
    files["zstd-dictionary/events.zstd"] = b"\x28\xb5\x2f\xfd\x01\x48\x07" + zstd_block(b"abc", last=True)
    files["zstd-skippable-only/events.zstd"] = struct.pack("<II", 0x184D2A53, 5) + b"skip!"
    crc = bytearray(gz(allb))
    crc[-8] ^= 0xFF
    files["gzip-crc/events.gz"] = bytes(crc)
    files["gzip-truncated/events.gz"] = gz_cut(allb + PARTIAL_23)
    z = Zip()
    z.add("application_1_0001", allb)
    files["zip-gz/events.zip.gz"] = gz(z.bytes())
    files["gzip-zstd/events.gz"] = gz(zstd_frame(allb))
    files["plain-gz/events.gz"] = allb
    files["zstd-lz4-name/events.lz4"] = zstd_frame(allb)
    files["lz4-checksum/events.lz4"] = (lz4_block(L(1, 21), 15) + lz4_block(L(22, 22), 15, check=1)
                                        + lz4_end(15))
    files["lz4-huge/events.lz4"] = b"LZ4Block" + bytes([0x1F]) + struct.pack("<III", 3, 65 * 1024 * 1024, 0) + b"abc"
    return files


def app_start_line(app_start, app_id):
    import json
    return json.dumps(app_start(100000, app_id=app_id), separators=(",", ":")).encode("utf-8")


def zip_set_entries(Zip):
    """ARC-06: a set of 10,001 entries, above 001a's archive-entry ceiling."""
    def build():
        z = Zip()
        z.add_dir(SET + "/")
        z.add(SET + "/" + STATUS, b"", method=0)
        for i in range(1, 10000):
            z.add(SET + "/" + ev(i), b"", method=0)
        return z.bytes()
    return build


# ---------------------------------------------------------------- Databricks and EMR (task T052)

DBC_CONTEXT = 4242424242


def dbc_meta(number, version="4.1.4", context=DBC_CONTEXT, drop=None):
    import json
    record = {"Event": "DBCEventLoggingListenerMetadata", "Rollover Number": number,
              "SparkContext Id": context, "Spark Version": version, "Timestamp": 1700000000000 + number}
    if drop:
        del record[drop]
    return json.dumps(record, separators=(",", ":")).encode("utf-8") + b"\n"


def log_start_line(version):
    return ('{"Event":"SparkListenerLogStart","Spark Version":"%s"}\n' % version).encode("utf-8")


def build_vendor(b_lines, lines_to_bytes, Zip):
    B = b_lines()

    def L(a, z):
        return lines_to_bytes(B[a - 1:z])

    allb = L(1, 22)
    rot0, rot1, cur = "eventlog-2026-12-31--10-00.gz", "eventlog-2026-12-31--11-00.gz", "eventlog"
    files = {}

    def dbc(name, parts):
        for fname, data in parts.items():
            files["%s/logs/%s" % (name, fname)] = data

    full = {rot0: gz(dbc_meta(0) + L(1, 11)), rot1: gz(dbc_meta(1) + L(12, 19)), cur: dbc_meta(2) + L(20, 22)}
    dbc("dbc-rollover", full)
    z = Zip()
    for fname in (cur, rot1, rot0):
        z.add(fname, full[fname])
    files["dbc-rollover-zip/events.zip"] = z.bytes()
    dbc("dbc-no-metadata", {rot0: full[rot0], rot1: gz(L(12, 19)), cur: full[cur]})
    dbc("dbc-invalid-metadata", {rot0: full[rot0], rot1: gz(dbc_meta(1, drop="SparkContext Id") + L(12, 19)),
                                 cur: full[cur]})
    dbc("dbc-two-contexts", {rot0: full[rot0], rot1: gz(dbc_meta(1, context=999) + L(12, 19)), cur: full[cur]})
    dbc("dbc-repeated-number", {rot0: full[rot0], rot1: gz(dbc_meta(0) + L(12, 19)), cur: full[cur]})
    dbc("dbc-leading-gap", {rot1: gz(dbc_meta(1) + L(1, 19)), cur: full[cur]})
    dbc("dbc-middle-gap", {rot0: full[rot0], cur: dbc_meta(2) + L(12, 22)})
    dbc("dbc-stray-json", dict(full, **{"databricks_pricing.json": b'{"price":1}\n'}))
    inner = Zip()
    inner.add("eventlog", dbc_meta(0) + L(1, 11))
    dbc("dbc-nested-part", {"eventlog-2026-12-31--10-00.zip.gz": gz(inner.bytes()), rot1: full[rot1], cur: full[cur]})
    dbc("dbc-stray-pretty-json", dict(full, **{"databricks_pricing.json": b'{\n  "price": 1\n}\n'}))
    files["dbc-single-part-2/eventlog"] = dbc_meta(2) + allb
    files["dbc-metadata-only/eventlog"] = dbc_meta(0) + log_start_line("4.1.4")
    files["dbc-contradictory-version/eventlog"] = dbc_meta(0) + log_start_line("3.5.10") + allb
    files["dbc-later-context/eventlog"] = dbc_meta(0) + allb + dbc_meta(0, context=777)
    files["dbc-later-metadata/eventlog"] = dbc_meta(0) + allb + dbc_meta(7)
    files["dbc-single/eventlog"] = dbc_meta(0, version="3.1.2") + allb
    files["emr-version/events.jsonl"] = log_start_line("3.0.1-amzn-0") + allb
    return files
