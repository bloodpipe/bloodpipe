#!/usr/bin/env python3
"""Independent Zstandard frame walker (RFC 8878 framing only, no decoding).

Lists every frame and block with its compressed offset, so test vectors can be
cut at exact structural points and the Blood spike's reports checked against a
parser that does not share its code. Run with `python3 -I`.

Usage:
  zframes.py list FILE            # JSON summary of frames and blocks
  zframes.py cut FILE OUT WHERE   # write a damaged copy (see CUTS below)
"""
import json
import sys

FRAME_MAGIC = 0xFD2FB528


def walk(data):
    frames = []
    at = 0
    n = len(data)
    while at < n:
        if n - at < 4:
            return frames, {"error": "partial_magic", "at": at}
        magic = int.from_bytes(data[at:at + 4], "little")
        if 0x184D2A50 <= magic <= 0x184D2A5F:
            if n - at < 8:
                return frames, {"error": "truncated_skippable", "at": at}
            size = int.from_bytes(data[at + 4:at + 8], "little")
            end = at + 8 + size
            if end > n:
                return frames, {"error": "truncated_skippable", "at": at}
            frames.append({"kind": "skippable", "offset": at, "end": end, "size": size})
            at = end
            continue
        if magic != FRAME_MAGIC:
            return frames, {"error": "bad_magic", "at": at}
        start = at
        at += 4
        if at >= n:
            return frames, {"error": "truncated_header", "at": start}
        fhd = data[at]
        fcs_flag = fhd >> 6
        single = (fhd >> 5) & 1
        checksum = (fhd >> 2) & 1
        did_flag = fhd & 3
        did_len = [0, 1, 2, 4][did_flag]
        fcs_len = [1 if single else 0, 2, 4, 8][fcs_flag]
        hlen = 1 + (0 if single else 1) + did_len + fcs_len
        if at + hlen > n:
            return frames, {"error": "truncated_header", "at": start}
        p = at + 1
        window = None
        if not single:
            wd = data[p]
            p += 1
            exp = wd >> 3
            mant = wd & 7
            base = 1 << (10 + exp)
            window = base + (base // 8) * mant
        p += did_len
        fcs = None
        if fcs_len:
            fcs = int.from_bytes(data[p:p + fcs_len], "little")
            if fcs_len == 2:
                fcs += 256
            p += fcs_len
        if single:
            window = fcs
        at = start + 4 + hlen
        blocks = []
        while True:
            if at + 3 > n:
                return frames + [{"kind": "zstd", "offset": start, "partial": True, "blocks": blocks}], {
                    "error": "truncated_block_header" if at < n else "missing_last_block", "at": at}
            bh = int.from_bytes(data[at:at + 3], "little")
            last = bh & 1
            btype = (bh >> 1) & 3
            bsize = bh >> 3
            wire = 1 if btype == 1 else bsize
            blocks.append({"offset": at, "type": ["raw", "rle", "compressed", "reserved"][btype],
                           "size": bsize, "last": bool(last)})
            if at + 3 + wire > n:
                return frames + [{"kind": "zstd", "offset": start, "partial": True, "blocks": blocks}], {
                    "error": "truncated_block_data", "at": at}
            at += 3 + wire
            if last:
                break
        if checksum:
            if at + 4 > n:
                return frames + [{"kind": "zstd", "offset": start, "partial": True, "blocks": blocks}], {
                    "error": "truncated_checksum", "at": at}
            at += 4
        frames.append({"kind": "zstd", "offset": start, "end": at, "window": window,
                       "content_size": fcs, "checksum": bool(checksum), "blocks": blocks})
    return frames, None


def summary(data):
    frames, err = walk(data)
    zs = [f for f in frames if f["kind"] == "zstd" and not f.get("partial")]
    return {
        "bytes": len(data),
        "frames": len(zs),
        "skippable": sum(1 for f in frames if f["kind"] == "skippable"),
        "checksummed": sum(1 for f in zs if f["checksum"]),
        "max_window": max((f["window"] or 0 for f in zs), default=0),
        "with_content_size": sum(1 for f in zs if f["content_size"] is not None),
        "max_blocks_per_frame": max((len(f["blocks"]) for f in zs), default=0),
        "error": err,
        "frame_list": frames,
    }


def complete_frames(data):
    frames, err = walk(data)
    if err:
        raise SystemExit("input is not a clean stream: %r" % (err,))
    return [f for f in frames if f["kind"] == "zstd"]


def cut(data, where):
    """Return a damaged copy. Every cut targets the LAST zstd frame."""
    frames = complete_frames(data)
    last = frames[-1]
    blocks = last["blocks"]
    if where == "mid_block":
        # Inside the data of the last frame's final block.
        b = blocks[-1]
        wire = 1 if b["type"] == "rle" else b["size"]
        assert wire >= 2, "final block too small to cut inside"
        return data[:b["offset"] + 3 + wire // 2]
    if where == "mid_block_header":
        return data[:blocks[-1]["offset"] + 1]
    if where == "mid_frame_header":
        return data[:last["offset"] + 5]
    if where == "missing_last_block":
        # End exactly after a complete non-final block: no end-of-frame marker.
        assert len(blocks) >= 2, "last frame has a single block"
        b = blocks[-2]
        wire = 1 if b["type"] == "rle" else b["size"]
        return data[:b["offset"] + 3 + wire]
    if where == "missing_checksum":
        assert last["checksum"], "last frame has no checksum"
        return data[:last["end"] - 2]
    if where == "bad_checksum":
        assert last["checksum"], "last frame has no checksum"
        out = bytearray(data)
        out[last["end"] - 1] ^= 0x5A
        return bytes(out)
    if where == "garbage_tail":
        return data + b"GARBAGE-TAIL\n"
    if where == "short_garbage_tail":
        return data + b"\x00\x00"
    if where == "zero_tail":
        return data + bytes(4096)
    if where == "corrupt_block":
        # Flip a byte in the middle of the first compressed block payload.
        for f in frames:
            for b in f["blocks"]:
                if b["type"] == "compressed" and b["size"] >= 16:
                    out = bytearray(data)
                    out[b["offset"] + 3 + b["size"] // 2] ^= 0xFF
                    return bytes(out)
        raise SystemExit("no compressed block to corrupt")
    if where == "corrupt_last_frame":
        # Flip a byte in the first compressed block of the last frame.
        for b in last["blocks"]:
            if b["type"] == "compressed" and b["size"] >= 16:
                out = bytearray(data)
                out[b["offset"] + 3 + 5] ^= 0xFF
                return bytes(out)
        raise SystemExit("last frame has no compressed block")
    if where == "reserved_block":
        out = bytearray(data)
        o = frames[0]["blocks"][0]["offset"]
        out[o] = (out[o] & ~0x06) | 0x06
        return bytes(out)
    raise SystemExit("unknown cut " + where)


def main(argv):
    if argv[1] == "list":
        with open(argv[2], "rb") as fh:
            s = summary(fh.read())
        if len(argv) < 4 or argv[3] != "--blocks":
            s.pop("frame_list")
        print(json.dumps(s, sort_keys=True))
    elif argv[1] == "cut":
        with open(argv[2], "rb") as fh:
            data = fh.read()
        with open(argv[3], "wb") as fh:
            fh.write(cut(data, argv[4]))
    elif argv[1] == "skippable":
        # zframes.py skippable OUT SIZE: one skippable frame of SIZE bytes.
        size = int(argv[3])
        with open(argv[2], "wb") as fh:
            fh.write((0x184D2A50 + 7).to_bytes(4, "little") + size.to_bytes(4, "little") + bytes(size))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
