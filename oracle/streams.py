"""Independent stream decoders for the reference reducer (slice 002, task T021).

Written from each format's description, sharing no code with Bloodpipe:
Zstandard through Python's `compression.zstd` (3.14 or later), gzip through
`zlib`, and lz4-java's, snappy-java's and compress-lzf's framings with raw
block decoders of their own. Each `decode_*` returns `(bytes, fault)`, where
fault is None for a clean stream, or one of "empty", "truncated", "corrupt",
"limit" and "unsupported" (research R4 and its equivalents): the bytes are
those decoded before the fault. Only the standard library is used.
"""

import struct
import zlib

WINDOW_CEILING = 64 * 1024 * 1024
MASK28 = 0x0FFFFFFF

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
GZIP_MAGIC = b"\x1f\x8b"
LZ4_MAGIC = b"LZ4Block"
SNAPPY_MAGIC = b"\x82SNAPPY\x00"
LZF_MAGIC = b"ZV"

SIGNATURES = {"zstd": ZSTD_MAGIC, "gzip": GZIP_MAGIC, "lz4": LZ4_MAGIC,
              "snappy": SNAPPY_MAGIC, "lzf": LZF_MAGIC}


def signature_codec(data):
    """The codec whose signature starts `data`, or None (spec COD-01)."""
    if len(data) >= 4:
        magic = int.from_bytes(data[:4], "little")
        if 0x184D2A50 <= magic <= 0x184D2A5F:
            return "zstd"
    for codec, sig in SIGNATURES.items():
        if data.startswith(sig):
            return codec
    return None


# ---------------------------------------------------------------- Zstandard

def _zstd_window(data, at):
    """The window a standard frame at `at` declares, or None when the header is short."""
    if len(data) < at + 5:
        return None
    fhd = data[at + 4]
    single = (fhd >> 5) & 1
    fcs_flag = fhd >> 6
    dict_flag = fhd & 3
    pos = at + 5
    if not single:
        if len(data) < pos + 1:
            return None
        wd = data[pos]
        exponent, mantissa = wd >> 3, wd & 7
        base = 1 << (10 + exponent)
        return base + (base // 8) * mantissa
    pos += [0, 1, 2, 4][dict_flag]
    size_len = [0, 2, 4, 8][fcs_flag] if fcs_flag else 1
    if len(data) < pos + size_len:
        return None
    size = int.from_bytes(data[pos:pos + size_len], "little")
    if size_len == 2:
        size += 256
    return size


def _zstd_has_dict(data, at):
    return len(data) > at + 4 and (data[at + 4] & 3) != 0


def decode_zstd(data, budget):
    from compression import zstd
    out = bytearray()
    at = 0
    n = len(data)
    if n == 0:
        return b"", "empty"
    while at < n:
        if n - at < 4:
            if at == 0 and ZSTD_MAGIC.startswith(data):
                return bytes(out), "empty"
            return bytes(out), "corrupt"
        magic = int.from_bytes(data[at:at + 4], "little")
        if 0x184D2A50 <= magic <= 0x184D2A5F:
            if n - at < 8:
                return bytes(out), "truncated"
            size = int.from_bytes(data[at + 4:at + 8], "little")
            if at + 8 + size > n:
                return bytes(out), "truncated"
            at += 8 + size
            continue
        if data[at:at + 4] != ZSTD_MAGIC:
            return bytes(out), "corrupt"
        window = _zstd_window(data, at)
        if window is not None and window > WINDOW_CEILING:
            return bytes(out), "limit"
        if _zstd_has_dict(data, at):
            return bytes(out), "unsupported"
        d = zstd.ZstdDecompressor()
        try:
            got = d.decompress(data[at:])
        except zstd.ZstdError:
            # Feed one byte at a time to keep the bytes decoded before the error.
            d = zstd.ZstdDecompressor()
            for i in range(at, n):
                try:
                    out += d.decompress(data[i:i + 1])
                except zstd.ZstdError:
                    return bytes(out), "corrupt"
                if d.eof:
                    break
            return bytes(out), "corrupt"
        out += got
        if len(out) > budget:
            return bytes(out[:budget]), "limit"
        if not d.eof:
            return bytes(out), "truncated"
        at = n - len(d.unused_data)
    return bytes(out), None


# ---------------------------------------------------------------- gzip

def decode_gzip(data, budget):
    out = bytearray()
    at = 0
    n = len(data)
    if n < 2:
        return b"", "empty" if GZIP_MAGIC.startswith(data) else "corrupt"
    while at < n:
        if data[at:at + 2] != GZIP_MAGIC:
            if n - at < 2 and GZIP_MAGIC.startswith(data[at:]):
                return bytes(out), "truncated"
            return bytes(out), "corrupt"
        d = zlib.decompressobj(16 + 15)
        try:
            out += d.decompress(data[at:])
        except zlib.error:
            d = zlib.decompressobj(16 + 15)
            for i in range(at, n):
                try:
                    out += d.decompress(data[i:i + 1])
                except zlib.error:
                    return bytes(out), "corrupt"
            return bytes(out), "corrupt"
        if len(out) > budget:
            return bytes(out[:budget]), "limit"
        if not d.eof:
            return bytes(out), "truncated"
        at = n - len(d.unused_data)
    return bytes(out), None


# ---------------------------------------------------------------- XXHash32 and LZ4

P1, P2, P3, P4, P5 = 2654435761, 2246822519, 3266489917, 668265263, 374761393
M32 = 0xFFFFFFFF


def _rotl(x, r):
    return ((x << r) | (x >> (32 - r))) & M32


def xxh32(data, seed):
    n = len(data)
    i = 0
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


class BlockError(Exception):
    pass


def lz4_raw(src, expected):
    out = bytearray()
    i, n = 0, len(src)
    while True:
        if i >= n:
            raise BlockError("lz4 block ends early")
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                if i >= n:
                    raise BlockError("lz4 literal length")
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        if i + lit > n:
            raise BlockError("lz4 literals")
        out += src[i:i + lit]
        i += lit
        if i == n:
            break
        if i + 2 > n:
            raise BlockError("lz4 offset")
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0 or off > len(out):
            raise BlockError("lz4 offset")
        ml = token & 15
        if ml == 15:
            while True:
                if i >= n:
                    raise BlockError("lz4 match length")
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - off
        for k in range(ml):
            out.append(out[start + k])
        if len(out) > expected:
            raise BlockError("lz4 overrun")
    if len(out) != expected:
        raise BlockError("lz4 length")
    return bytes(out)


def decode_lz4(data, budget):
    """lz4-java LZ4BlockOutputStream; streams may be concatenated."""
    out = bytearray()
    at, n = 0, len(data)
    if n == 0:
        return b"", "empty"
    ended = False
    while at < n:
        if n - at < 21:
            if LZ4_MAGIC.startswith(data[at:at + 8]) or data[at:at + 8] == LZ4_MAGIC:
                return bytes(out), ("empty" if at == 0 and n < 8 else "truncated")
            return bytes(out), "corrupt"
        if data[at:at + 8] != LZ4_MAGIC:
            return bytes(out), "corrupt"
        token = data[at + 8]
        method, level = token & 0xF0, token & 0x0F
        clen, dlen, check = struct.unpack_from("<III", data, at + 9)
        at += 21
        if method not in (0x10, 0x20):
            return bytes(out), "corrupt"
        if dlen > (1 << (10 + level)) or dlen > WINDOW_CEILING or clen > WINDOW_CEILING:
            return bytes(out), "limit"
        if clen == 0 and dlen == 0:
            ended = True
            continue
        ended = False
        if n - at < clen:
            return bytes(out), "truncated"
        block = data[at:at + clen]
        at += clen
        try:
            if method == 0x10:
                if clen != dlen:
                    raise BlockError("raw lengths")
                plain = bytes(block)
            else:
                plain = lz4_raw(block, dlen)
        except BlockError:
            return bytes(out), "corrupt"
        if xxh32(plain, 0x9747B28C) & MASK28 != check:
            return bytes(out), "corrupt"
        out += plain
        if len(out) > budget:
            return bytes(out[:budget]), "limit"
    return bytes(out), None if ended else "truncated"


# ---------------------------------------------------------------- Snappy

def _varint(src):
    value, shift, i = 0, 0, 0
    while True:
        if i >= len(src) or i >= 5:
            raise BlockError("snappy varint")
        b = src[i]
        i += 1
        value |= (b & 0x7F) << shift
        shift += 7
        if b < 0x80:
            return value, i


def snappy_raw(src, expected):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        tag = src[i]
        i += 1
        kind = tag & 3
        if kind == 0:
            ln = tag >> 2
            if ln >= 60:
                extra = ln - 59
                if i + extra > n:
                    raise BlockError("snappy literal length")
                ln = int.from_bytes(src[i:i + extra], "little")
                i += extra
            ln += 1
            if i + ln > n:
                raise BlockError("snappy literal")
            out += src[i:i + ln]
            i += ln
        else:
            if kind == 1:
                if i + 1 > n:
                    raise BlockError("snappy copy")
                ln = ((tag >> 2) & 7) + 4
                off = ((tag >> 5) << 8) | src[i]
                i += 1
            elif kind == 2:
                if i + 2 > n:
                    raise BlockError("snappy copy")
                ln = (tag >> 2) + 1
                off = int.from_bytes(src[i:i + 2], "little")
                i += 2
            else:
                if i + 4 > n:
                    raise BlockError("snappy copy")
                ln = (tag >> 2) + 1
                off = int.from_bytes(src[i:i + 4], "little")
                i += 4
            if off == 0 or off > len(out):
                raise BlockError("snappy offset")
            start = len(out) - off
            for k in range(ln):
                out.append(out[start + k])
        if len(out) > expected:
            raise BlockError("snappy overrun")
    if len(out) != expected:
        raise BlockError("snappy length")
    return bytes(out)


def decode_snappy(data, budget):
    """snappy-java SnappyOutputStream: header, then length-prefixed raw blocks."""
    out = bytearray()
    n = len(data)
    if n < 16:
        return b"", ("empty" if SNAPPY_MAGIC.startswith(data[:8]) and n < 8 else
                     "truncated" if data[:8] == SNAPPY_MAGIC else "corrupt")
    if data[:8] != SNAPPY_MAGIC:
        return b"", "corrupt"
    at = 16
    while at < n:
        if data.startswith(SNAPPY_MAGIC, at):
            if n - at < 16:
                return bytes(out), "truncated"
            at += 16
            continue
        if n - at < 4:
            return bytes(out), "truncated"
        (clen,) = struct.unpack_from(">I", data, at)
        at += 4
        if n - at < clen:
            return bytes(out), "truncated"
        raw = data[at:at + clen]
        at += clen
        try:
            ulen, _ = _varint(raw)
            if ulen > WINDOW_CEILING:
                return bytes(out), "limit"
            plain = snappy_raw(raw[_varint(raw)[1]:], ulen)
        except BlockError:
            return bytes(out), "corrupt"
        out += plain
        if len(out) > budget:
            return bytes(out[:budget]), "limit"
    return bytes(out), None


# ---------------------------------------------------------------- LZF

def lzf_raw(src, expected):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        ctrl = src[i]
        i += 1
        if ctrl < 32:
            ln = ctrl + 1
            if i + ln > n:
                raise BlockError("lzf literal")
            out += src[i:i + ln]
            i += ln
        else:
            ln = ctrl >> 5
            if ln == 7:
                if i >= n:
                    raise BlockError("lzf length")
                ln += src[i]
                i += 1
            if i >= n:
                raise BlockError("lzf reference")
            ref = len(out) - ((ctrl & 0x1F) << 8) - src[i] - 1
            i += 1
            if ref < 0:
                raise BlockError("lzf back reference")
            for k in range(ln + 2):
                out.append(out[ref + k])
        if len(out) > expected:
            raise BlockError("lzf overrun")
    if len(out) != expected:
        raise BlockError("lzf length")
    return bytes(out)


def decode_lzf(data, budget):
    """compress-lzf chunks: "ZV", type, lengths, payload."""
    out = bytearray()
    at, n = 0, len(data)
    if n == 0:
        return b"", "empty"
    while at < n:
        if n - at < 2:
            return bytes(out), ("empty" if at == 0 else "truncated") if LZF_MAGIC.startswith(data[at:]) else "corrupt"
        if data[at:at + 2] != LZF_MAGIC:
            return bytes(out), "corrupt"
        if n - at < 3:
            return bytes(out), "truncated"
        kind = data[at + 2]
        if kind == 0:
            if n - at < 5:
                return bytes(out), "truncated"
            (ln,) = struct.unpack_from(">H", data, at + 3)
            at += 5
            if n - at < ln:
                return bytes(out), "truncated"
            out += data[at:at + ln]
            at += ln
        elif kind == 1:
            if n - at < 7:
                return bytes(out), "truncated"
            clen, ulen = struct.unpack_from(">HH", data, at + 3)
            at += 7
            if n - at < clen:
                return bytes(out), "truncated"
            try:
                out += lzf_raw(data[at:at + clen], ulen)
            except BlockError:
                return bytes(out), "corrupt"
            at += clen
        else:
            return bytes(out), "corrupt"
        if len(out) > budget:
            return bytes(out[:budget]), "limit"
    return bytes(out), None


DECODERS = {"zstd": decode_zstd, "gzip": decode_gzip, "lz4": decode_lz4,
            "snappy": decode_snappy, "lzf": decode_lzf}


def decode(codec, data, budget):
    return DECODERS[codec](data, budget)
