# 0010: Codec decoders and their framing gates

- **Status:** accepted for slice 002 (tasks T015, T016 and T048): all three
  gates passed on 31 December 2026, so LZ4, Snappy and LZF ship.
- **Date:** 2026-12-31.
- **Constitution:** 1.3.0, principle VII ("every new dependency with its
  record") and principle VIII (fixture-driven compatibility).
- **Brief:** section 10 ("Spark LZ4, LZF and Snappy require independent
  framing tests"), section 13 (64 MiB codec window), the accepted change of
  30 December 2026 adopting codec detection by signature in slice 002.
- **Feature:** `specs/002-rolling-and-compressed/` (research R7 to R10, spec
  COD-06 and COD-07, `data-model.md` `CodecGate`).

## Context

Spark writes LZ4, Snappy and LZF through Java libraries whose stream framing
is their own: lz4-java's `LZ4BlockOutputStream`, snappy-java's
`SnappyOutputStream` and compress-lzf's `LZFOutputStream`. The framing is
small and Bloodpipe writes it itself (`codec/lz4.blood`, `codec/snappy.blood`,
`codec/lzf.blood`). Inside the framing, LZ4 and Snappy carry standard raw
blocks. Research R7 and R8 left one question per codec: decode those raw
blocks with the first-party Blood package or with Bloodpipe's own decoder.

Research R7 and R8 set the condition: adopt the package only if its block API
decodes into a caller-bounded buffer, reports typed errors and uses no `ffi`.

## Review of the packages

Both packages were added to a scratch project outside this repository
(`blood pkg add lz4 snappy`), which locked them at the `v0.0.26` tag of the
Blood repository, commit `5e39bf1df33b6f948a10ad29dc8060682bf0233d`, and their
source was read from the package cache.

| Package | Locked hash | Manifest | Block API used | Errors |
| --- | --- | --- | --- | --- |
| `lz4` 0.1.0 (`pkg/lz4`) | `blake3:6d27a048483cf7a8c676885c24400c9ccb2d09cab6000352267f04c3ec666c4f` | `caps: []`, `allow_ffi: false`, no dependencies. | `lz4.decompress_block_slice(src: [u8], mut dst: [u8]) -> u64 fails { Error }`: decodes into the caller's slice, never past it. | `lz4.Error`: `Truncated`, `Corrupt`, `OutputTooLarge` and frame-only variants. |
| `snappy` 0.1.0 (`pkg/snappy`) | `blake3:8ce80419f8af7b49b78e723b928bd847508549a77c60bcd67d26f5a699c0a9ac` | `caps: []`, `allow_ffi: false`, no dependencies. | `snappy.decompress_slice(src: [u8], mut dst: [u8]) -> u64 fails { Error }`: decodes into the caller's slice; `snappy.uncompressed_length(src)` reads the declared length without decoding. | `snappy.Error`: `Truncated`, `Corrupt`, `OutputTooLarge` and frame-only variants. |

Both meet the condition. Each declared block length is checked against
`Limits.max_codec_window_bytes` (64 MiB) and, for LZ4, against the block size
its token declares, before Bloodpipe allocates the destination, so the
packages never see an untrusted allocation size.

## Decision

1. **LZ4:** Bloodpipe's own `codec/lz4.blood` decodes lz4-java's framing and
   checks each block's XXHash32 (seed `0x9747b28c`, low 28 bits) with its own
   `codec/xxhash32.blood`; the raw blocks go through the `lz4` package's
   `decompress_block_slice` (task T015).
2. **Snappy:** Bloodpipe's own `codec/snappy.blood` decodes snappy-java's
   framing; the raw blocks go through the `snappy` package's
   `uncompressed_length` and `decompress_slice` (task T016).
3. **LZF:** no package exists; `codec/lzf.blood` decodes compress-lzf's chunks
   and the LZF block format itself (research R9).
4. **Gate:** each of the three ships only if its gate of research R10 passes;
   a codec that fails keeps `UNSUPPORTED_CODEC`. The outcomes are recorded
   below by task T048.

## Gate outcomes

Each gate is research R10's three checks, run on macOS arm64 with the pinned
toolchain on 31 December 2026 (`data-model.md` `CodecGate`):

| Codec | Spark's digests (check 1) | Synthetic vectors (check 2) | Differential fuzz (check 3) | Passed |
| --- | --- | --- | --- | --- |
| LZ4 | Both FX1 captures (3.5.10 and 4.1.4) decode to the byte count and SHA-256 Spark's own reader recorded in `MANIFEST.json` (`codec/spark_digests_tests.blood`). | 15 vectors at 9 chunk sizes from 1 byte to 1 MiB: classes, decoded lengths and prefixes as `codec/vectors/expected.tsv` states (`codec/lz4_tests.blood`). | 9,000 damaged streams (seeds 1 to 3): 0 unsafe acceptances; 40 accepted by both with identical bytes, the rest refused by both. | Yes |
| Snappy | As LZ4. | 10 vectors at 9 chunk sizes (`codec/snappy_tests.blood`). | 9,000 cases: 0 unsafe acceptances; 716 accepted by both with identical bytes. Snappy has no checksum, so a flipped literal can decode to other valid bytes in every decoder. | Yes |
| LZF | As LZ4. | 11 vectors at 9 chunk sizes (`codec/lzf_tests.blood`). | 9,000 cases: 0 unsafe acceptances; 824 accepted by both with identical bytes. | Yes |

The same fuzz found no unsafe acceptance for Zstandard (seeds 1 to 3: 540
accepted by both, 71 refused only by Bloodpipe, whose decoder is stricter
than the reference's) or gzip (66 accepted by both). Every Zstandard file of
the FX1 captures also matches Spark's digests. The fuzz reference is
`oracle/streams.py`, which extends `fixtures/capture/scan.py`'s decoders with
LZ4 checksums, concatenated streams and the window ceiling.

## Consequences

- `package.blood` gains `lz4` and `snappy`, locked by `package.lock` at the
  same Blood tag as the toolchain; CI fetches them with `blood pkg fetch`
  and builds with `--frozen`.
- A toolchain upgrade re-locks both packages; the codec tests and the FX1
  digests re-run as part of that upgrade.
