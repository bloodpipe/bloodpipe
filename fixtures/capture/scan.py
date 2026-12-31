"""Fail if a fixture leaks anything identifying the capture host.

Usage: python3 -I fixtures/capture/scan.py PATH [PATH ...]

Each PATH is a file or a directory scanned recursively. Compressed Spark event
log files (.zstd, .lz4, .snappy, .lzf, optionally followed by .inprogress or,
for a History Server compacted file, .compact) are
decoded with the independent decoders below and both the raw and the decoded
bytes are scanned. Where a MANIFEST.json records Spark's own decoded digest
for a file, the decoded bytes must match it.

The scan looks for this machine's host names, user name and full name, home
directory, non-loopback IPv4 addresses, every host environment value of eight
or more characters, and host-only path prefixes. It prints the kind of match
and, for environment values, the variable name, never the value itself.

Exit status: 0 clean, 1 a leak or digest mismatch, 2 usage or decode error.
"""

import hashlib
import json
import os
import pwd
import re
import socket
import subprocess
import sys

MIN_ENV_LEN = 8

# Environment variables whose values are generic and legitimately appear in
# container output (locale and terminal names). Everything else is checked.
GENERIC_ENV_NAMES = {"LANG", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "TERM", "COLORTERM",
                     "SHELL", "_", "OLDPWD", "SHLVL"}

PATH_PATTERNS = [b"/Users/", b"/private/var/folders/", b"/var/folders/", b"/Volumes/"]


# ---------------------------------------------------------------------------
# Needles.

def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def needles():
    out = []  # (kind, bytes, case_insensitive)

    def add(kind, value, ci=True):
        if value and len(value) >= 3:
            out.append((kind, value.encode("utf-8"), ci))

    host = socket.gethostname()
    add("host name", host)
    add("short host name", host.split(".")[0])
    for key in ("ComputerName", "LocalHostName", "HostName"):
        add("scutil %s" % key, run(["scutil", "--get", key]))
    pw = pwd.getpwuid(os.getuid())
    add("user name", pw.pw_name)
    add("login name", os.environ.get("USER", ""))
    gecos = pw.pw_gecos.split(",")[0].strip()
    add("full name", gecos)
    home = os.path.expanduser("~")
    add("home path", home, ci=False)
    add("home path (resolved)", os.path.realpath(home), ci=False)
    for ip in re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", run(["ifconfig"])):
        if not ip.startswith("127."):
            add("host IPv4 address", ip, ci=False)
    for name, value in sorted(os.environ.items()):
        if name in GENERIC_ENV_NAMES or len(value) < MIN_ENV_LEN:
            continue
        add("environment value of $%s" % name, value, ci=False)
        if os.pathsep in value:
            for i, part in enumerate(value.split(os.pathsep)):
                if len(part) >= MIN_ENV_LEN and part.startswith(home):
                    add("environment value of $%s (part %d)" % (name, i), part, ci=False)
    for p in PATH_PATTERNS:
        out.append(("host-only path prefix %s" % p.decode(), p, False))
    # Deduplicate by bytes, keeping the first kind.
    seen, uniq = set(), []
    for kind, value, ci in out:
        key = (value.lower() if ci else value, ci)
        if key not in seen:
            seen.add(key)
            uniq.append((kind, value, ci))
    return uniq


# ---------------------------------------------------------------------------
# Independent decoders for Spark's event log codecs. Each returns
# (decoded_bytes, complete) and never raises on a truncated tail.

class DecodeError(Exception):
    pass


def decode_zstd(data):
    try:
        from compression import zstd  # Python 3.14+
    except ImportError:
        zstd = None
    if zstd is None:
        r = subprocess.run(["zstd", "-dc"], input=data, capture_output=True)
        return r.stdout, r.returncode == 0
    out = bytearray()
    rest = data
    while rest:
        d = zstd.ZstdDecompressor()
        try:
            out += d.decompress(rest)
        except zstd.ZstdError as e:
            raise DecodeError("zstd: %s" % e)
        if not d.eof:
            return bytes(out), False
        rest = d.unused_data
    return bytes(out), True


def lz4_block(src, expected_len):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]; i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]; i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8); i += 2
        if off == 0 or off > len(out):
            raise DecodeError("lz4: bad offset")
        ml = token & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - off
        for k in range(ml):
            out.append(out[start + k])
    if len(out) != expected_len:
        raise DecodeError("lz4: length mismatch")
    return bytes(out)


def decode_lz4(data):
    # lz4-java LZ4BlockOutputStream framing.
    out, i = bytearray(), 0
    while i < len(data):
        if len(data) - i < 21:
            return bytes(out), False
        if data[i:i + 8] != b"LZ4Block":
            raise DecodeError("lz4: bad block magic")
        token = data[i + 8]
        clen = int.from_bytes(data[i + 9:i + 13], "little")
        dlen = int.from_bytes(data[i + 13:i + 17], "little")
        i += 21
        if clen == 0 and dlen == 0:
            return bytes(out), i == len(data)
        if len(data) - i < clen:
            return bytes(out), False
        block = data[i:i + clen]; i += clen
        method = token & 0xF0
        if method == 0x10:
            out += block
        elif method == 0x20:
            out += lz4_block(block, dlen)
        else:
            raise DecodeError("lz4: unknown method")
    return bytes(out), False


def snappy_raw(src):
    i, ulen, shift = 0, 0, 0
    while True:
        b = src[i]; i += 1
        ulen |= (b & 0x7F) << shift
        shift += 7
        if b < 0x80:
            break
    out = bytearray()
    n = len(src)
    while i < n:
        tag = src[i]; i += 1
        t = tag & 3
        if t == 0:
            ln = tag >> 2
            if ln >= 60:
                extra = ln - 59
                ln = int.from_bytes(src[i:i + extra], "little"); i += extra
            ln += 1
            out += src[i:i + ln]; i += ln
            continue
        if t == 1:
            ln = ((tag >> 2) & 7) + 4
            off = ((tag >> 5) << 8) | src[i]; i += 1
        elif t == 2:
            ln = (tag >> 2) + 1
            off = int.from_bytes(src[i:i + 2], "little"); i += 2
        else:
            ln = (tag >> 2) + 1
            off = int.from_bytes(src[i:i + 4], "little"); i += 4
        if off == 0 or off > len(out):
            raise DecodeError("snappy: bad offset")
        start = len(out) - off
        for k in range(ln):
            out.append(out[start + k])
    if len(out) != ulen:
        raise DecodeError("snappy: length mismatch")
    return bytes(out)


def decode_snappy(data):
    # snappy-java SnappyOutputStream framing: 8-byte magic, two big-endian
    # version ints, then length-prefixed raw snappy chunks.
    magic = b"\x82SNAPPY\x00"
    if not data.startswith(magic):
        raise DecodeError("snappy: bad stream magic")
    out, i = bytearray(), 16
    while i < len(data):
        if data.startswith(magic, i):
            i += 16
            continue
        if len(data) - i < 4:
            return bytes(out), False
        clen = int.from_bytes(data[i:i + 4], "big"); i += 4
        if len(data) - i < clen:
            return bytes(out), False
        out += snappy_raw(data[i:i + clen]); i += clen
    return bytes(out), True


def lzf_raw(src, expected_len):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        ctrl = src[i]; i += 1
        if ctrl < 32:
            ln = ctrl + 1
            out += src[i:i + ln]; i += ln
            continue
        ln = ctrl >> 5
        if ln == 7:
            ln += src[i]; i += 1
        ref = len(out) - ((ctrl & 0x1F) << 8) - src[i] - 1; i += 1
        if ref < 0:
            raise DecodeError("lzf: bad back reference")
        for k in range(ln + 2):
            out.append(out[ref + k])
    if len(out) != expected_len:
        raise DecodeError("lzf: length mismatch")
    return bytes(out)


def decode_lzf(data):
    # compress-lzf chunk framing: "ZV", type, lengths, payload.
    out, i = bytearray(), 0
    while i < len(data):
        if len(data) - i < 5:
            return bytes(out), False
        if data[i:i + 2] != b"ZV":
            raise DecodeError("lzf: bad chunk signature")
        kind = data[i + 2]
        if kind == 0:
            ln = int.from_bytes(data[i + 3:i + 5], "big"); i += 5
            if len(data) - i < ln:
                return bytes(out), False
            out += data[i:i + ln]; i += ln
        elif kind == 1:
            if len(data) - i < 7:
                return bytes(out), False
            clen = int.from_bytes(data[i + 3:i + 5], "big")
            ulen = int.from_bytes(data[i + 5:i + 7], "big"); i += 7
            if len(data) - i < clen:
                return bytes(out), False
            out += lzf_raw(data[i:i + clen], ulen); i += clen
        else:
            raise DecodeError("lzf: unknown chunk type")
    return bytes(out), True


DECODERS = {".zstd": decode_zstd, ".lz4": decode_lz4, ".snappy": decode_snappy, ".lzf": decode_lzf}


def codec_suffix(name):
    base = name
    for tail in (".inprogress", ".compact"):
        if base.endswith(tail):
            base = base[:-len(tail)]
    for suffix in DECODERS:
        if base.endswith(suffix):
            return suffix
    return None


# ---------------------------------------------------------------------------

def manifest_digests(path):
    """Map absolute file path to its MANIFEST entry, for every MANIFEST above or at path."""
    out = {}
    roots = [path] if os.path.isdir(path) else [os.path.dirname(path)]
    for root in roots:
        for r, _dirs, files in os.walk(root):
            if "MANIFEST.json" in files:
                try:
                    m = json.load(open(os.path.join(r, "MANIFEST.json"), encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                for f in m.get("files", []):
                    out[os.path.normpath(os.path.join(r, f["path"]))] = f
    return out


def scan_bytes(label, data, needle_list):
    hits = []
    lower = data.lower()
    for kind, value, ci in needle_list:
        hay = lower if ci else data
        pos = hay.find(value.lower() if ci else value)
        if pos >= 0:
            hits.append("%s: %s at offset %d" % (label, kind, pos))
    return hits


def iter_files(paths):
    for p in paths:
        if os.path.isfile(p):
            yield p
        elif os.path.isdir(p):
            for r, dirs, files in os.walk(p):
                dirs.sort()
                for f in sorted(files):
                    yield os.path.join(r, f)
        else:
            sys.exit("scan: no such path: %s" % p)


def main(paths):
    if not paths:
        sys.exit(__doc__)
    needle_list = needles()
    problems, decode_errors = [], []
    expected = {}
    for p in paths:
        expected.update(manifest_digests(p))
    count = 0
    decoded_count = 0
    for path in iter_files(paths):
        count += 1
        data = open(path, "rb").read()
        problems += scan_bytes(path, data, needle_list)
        suffix = codec_suffix(os.path.basename(path))
        if suffix is None:
            continue
        try:
            decoded, complete = DECODERS[suffix](data)
        except (DecodeError, IndexError) as e:
            decode_errors.append("%s: %s" % (path, e))
            continue
        decoded_count += 1
        problems += scan_bytes(path + " (decoded)", decoded, needle_list)
        entry = expected.get(os.path.normpath(path))
        # A rolling directory marks itself in progress through its status file.
        parent = os.path.dirname(path)
        in_progress = path.endswith(".inprogress") or any(
            n.startswith("appstatus_") and n.endswith(".inprogress") for n in os.listdir(parent))
        if not complete and not in_progress:
            problems.append("%s: stream is truncated but the file is not in progress" % path)
        if entry and "decoded_sha256" in entry:
            if hashlib.sha256(decoded).hexdigest() != entry["decoded_sha256"]:
                problems.append("%s: decoded SHA-256 differs from Spark's (%d bytes here, %d from Spark)"
                                % (path, len(decoded), entry.get("decoded_bytes", -1)))
    for line in decode_errors:
        print("decode error: " + line, file=sys.stderr)
    for line in problems:
        print("LEAK OR MISMATCH: " + line, file=sys.stderr)
    status = "clean" if not problems and not decode_errors else "FAILED"
    print("scan: %s: %d file(s), %d decoded, %d needle(s), %d problem(s), %d decode error(s)" % (
        status, count, decoded_count, len(needle_list), len(problems), len(decode_errors)))
    if problems:
        return 1
    if decode_errors:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
