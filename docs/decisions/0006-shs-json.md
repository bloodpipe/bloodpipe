# ADR 0006: Byte-exact History Server JSON

- **Status:** accepted, 30 December 2026.
- **Date:** 30 December 2026.
- **Brief:** the accepted change of 30 December 2026 (direction after the
  second U0 run), which requires `bloodpipe api` to return "the same JSON the
  pinned History Server (Spark 4.1.4) returns"; `docs/shs-compatibility.md`.
- **Evidence:** [`spikes/shsjson/FINDINGS.md`](../../spikes/shsjson/FINDINGS.md),
  its 12 tests, and JVM ground truth generated in pinned containers with the
  jars Spark 4.1.4 bundles.

## Context

The History Server writes its REST answers with Jackson 2.21.2 and
`jackson-module-scala` 2.21.2 on Scala 2.13.17: pretty-printed, `NON_ABSENT`
inclusion, and dates in `yyyy-MM-dd'T'HH:mm:ss.SSS'GMT'`. Byte parity with
it depends on four behaviours that no Blood library provides:

- Java's `Double.toString`, which is not a plain shortest round trip.
- Jackson's string escaping, which escapes characters above U+FFFF as
  surrogate pairs.
- `SimpleDateFormat` over Java's hybrid Julian and Gregorian calendar.
- The iteration order of Scala's hash-based maps and sets.

`taskList` answers can be very large, so the writer must stream. The Python
prototype reproduces most of this, but SP2 found it wrong in three places
(subnormal doubles, dates outside years 1 to 9999 or before 1582, and the
two string escapes), none of which U3's captures happened to contain.

## Decision

1. **Write our own streaming writer.** Bloodpipe serialises through a writer
   with Jackson's `DefaultPrettyPrinter` layout that the caller drains at a
   fixed size (64 KiB in the spike). Field order is fixed by code, in each
   class's declared order. It never builds a document tree. Do not use
   `std.json.encode`, `encode_pretty_into` or `format_pretty`: their layout
   (`"k": v`, one array element per line, `[]`) and their number and escape
   formatting are not Jackson's.
2. **Format doubles with our own Schubfach implementation of Java's rule.**
   Write it from Giulietti's paper and the JDK 19 Javadoc, with integer
   arithmetic only and a power-of-ten table generated from its definition. Do
   not port OpenJDK source, which is GPL. Do not use
   `std.text.push_f64_shortest`: it differs in notation and in 3,840 of
   1,236,402 finite test values. NaN and infinities are written quoted, as
   Jackson does. No v1 field is `float` or `BigDecimal`, so nothing else is
   needed.
3. **Write strings with Jackson's escapes.** Use upper-case `\u00XX` for
   control bytes other than the five short escapes, raw UTF-8 up to U+FFFF,
   and escaped surrogate pairs above it.
4. **Write dates over the hybrid calendar.** Dates before 1582-10-15 use the
   Julian calendar, years are written as the year of the era padded to four
   digits, and the whole `i64` millisecond range is valid.
5. **Omit absent members.** A `None` or `null` member of a v1 object is left
   out; `null` appears only as an array element.
6. **Compute Scala order in Blood.** Port the hashes (`String.hashCode` over
   UTF-16, `Long` and `Int` `##`, `Hashing.improve`, MurmurHash3 `productHash`
   for `Tuple2`) and the iteration rules of `immutable.Map` (insertion order
   up to four entries, CHAMP order beyond), `mutable.HashMap` and
   `mutable.HashSet`, and `JsonProtocol.mapFromJson`. Replay must hand the
   writer each map's entries in Scala insertion order; the writer computes the
   rest.
7. **Fix one order for the three getter members.** `ApplicationAttemptInfo`
   writes `startTimeEpoch`, `endTimeEpoch` and `lastUpdatedEpoch` in an order
   that changes between History Server launches, because Jackson takes it from
   `Class.getDeclaredMethods()`. Bloodpipe writes them last, as `endTimeEpoch`,
   `lastUpdatedEpoch`, `startTimeEpoch`: the order 31 of U3's 36 History
   Server runs used, and the prototype's.
8. **Make the parity contract say so.** Propose for `docs/shs-compatibility.md`
   a normalisation N6: "member order of `startTimeEpoch`, `endTimeEpoch` and
   `lastUpdatedEpoch` in application attempts, because Jackson takes the order
   of getter-only properties from reflection, which varies between JVM
   launches". Its statement that member order is never normalised then holds
   for every other member. `eval/parity/diff.py` must compare normalised
   bodies order-sensitively (for example as `json.dumps` text of the
   normalised value); it currently compares parsed dictionaries, which ignore
   member order. This ADR does not edit either file.
9. **Keep lone surrogates as raw text.** Spark accepts `\uD800` in an event
   log, and the History Server echoes it as `\uD800`. A Blood `str` cannot
   hold it, and the reader refuses it today (`Surrogates.Reject`, ADR 0002).
   Recommended for slice 001b: keep string values the API echoes as their raw
   JSON text (`Pull.read_str_raw`) and transcode JSON escapes to Jackson
   escapes at output, which needs no `str`. Until then, Bloodpipe refuses such
   logs with an error and a documented difference.

## Evidence

These results come from the spike (Apple M2, macOS 27.2.1, Blood 0.0.26,
release build, shared machine under `nice`):

| Check | Result |
| --- | --- |
| Doubles against Jackson 2.21.2 on Temurin 21. | 0 mismatches in 1,250,877, including every power of two and ten with neighbours, the 2,000 smallest subnormals, 400,000 random bit patterns and 450,000 random short decimals. |
| Longs and ints. | 0 mismatches in 200,010. |
| Dates. | 0 mismatches in 603,634, across the whole `i64` range and the 1582 cutover. |
| Strings. | 0 mismatches in 1,164,113, including every Unicode scalar value. |
| Scala order against Scala 2.13.17. | 0 mismatches in 14,500 cases over five collection kinds. |
| A second JVM (the Spark image's Temurin 21.0.12.1). | All ground truth byte-identical. |
| Negative controls. | Every planted mismatch reported, none extra. |
| 13,210 captured History Server bodies from 36 inputs. | Blood equals Jackson on the same model in all 13,210; 12,981 byte-identical to the History Server; 188 equal after N1 or N2; 41 equal after N1 and the epoch-member order; 0 differ otherwise. |
| One million `TaskData` in a `taskList`. | 1.70 GB in about 1.65 s (about 1 GB/s), 2.2 MB peak RSS, 2 heap allocations in total. |
| Member order of `ApplicationAttemptInfo` over 30 fresh JVMs. | Two orders (25 and 5), each matching reflection order. |

## Consequences

- **No dependency is added.** Everything is in `std`.
- **Bloodpipe owns about 700 lines of formatting code**, all checked against
  ground truth that the JVM generates. The ground truth needs the jars from
  FX1's image, and `jvm/run.sh` reruns in under ten seconds. A change of
  Spark, Jackson or Scala version must rerun it before the pin moves.
- **The power-of-ten table is generated, not copied.** `gen_pow10.py` derives
  it from its definition, and the double check covers every exponent.
- **Replay owns insertion order.** The writer reproduces Scala's hash order,
  but a map of up to four entries keeps insertion order, and a
  `mapFromJson` map's order depends on its values as well as its keys. Replay
  must keep both, as the prototype does.
- **Two items need the owner.** N6 and the order-sensitive harness change
  (decision 8) alter the compatibility contract and U3's harness. U3's
  published totals still hold: the 41 affected responses were already counted
  as normalised under N1, but N1 also hid their member order.
- **The prototype has three serialisation defects** that no captured log
  triggers: `java_double` for the smallest subnormals, `date` outside years 1
  to 9999 and before 1582, and string escapes for control characters and
  characters above U+FFFF. They matter only if the prototype stays an oracle.
- **Platform evidence is incomplete.** All measurements are from macOS arm64;
  Linux x86-64 follows T01's CI.
