# SP2 findings: byte-exact History Server JSON in Blood

This spike answers task SP2 in `docs/plan.md`: can Blood 0.0.26 produce the
Spark History Server 4.1.4's JSON byte for byte? It can. Every formatter was
checked against a real JVM running the exact Jackson and Scala jars that
Spark 4.1.4 bundles, with zero mismatches, and the serialiser reproduces
12,981 of 13,210 captured History Server bodies byte for byte. The remaining
229 differ only in values the History Server takes from its clock or
filesystem, or in a member order the History Server itself does not keep
stable between runs (see "Member order that the History Server does not
fix").

The decision drawn from this is in
[`docs/decisions/0006-shs-json.md`](../../docs/decisions/0006-shs-json.md).

## Environment

The tests and measurements ran on this set-up:

| Item | Value |
| --- | --- |
| Compiler | `blood 0.0.26 (#26b18274, store vintage #33f2e756)`, no packages outside `std`. |
| Host | Apple M2, 24 GiB RAM, macOS 27.2.1 (26B131), arm64, Apple clang 21.0.0. |
| Ground-truth JVM | `eclipse-temurin:21-jdk@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d` (Temurin 21.0.13.1), no network, one container, `nice`, only the spike's own directories mounted. |
| Jars | Copied from FX1's Spark image `apache/spark@sha256:847f91f8…c6432c7` by `jvm/jars.sh`: `jackson-core` and `jackson-databind` 2.21.2, `jackson-annotations` 2.21, `jackson-module-scala_2.13` 2.21.2, `scala-library` 2.13.17. |
| Cross-check JVM | The Spark image's own Temurin 21.0.12.1 regenerated all ground truth byte-identically. |
| Load | Shared machine, every run under `nice`. Treat timings as indicative. |
| Linux x86-64 | Not measured in this spike. |

## How to reproduce

From `spikes/shsjson/`, with `~/.blood/bin` on `PATH`:

```sh
jvm/jars.sh                         # copy the jars out of the Spark image (no container runs)
jvm/run.sh                          # ground truth into .out/gt/ (about 7 s)
blood test && blood test --release  # 12 tests
blood check && blood lint           # both clean
blood build -o .out/spike_shsjson
.out/spike_shsjson verify doubles .out/gt/doubles.tsv    # and longs, dates, strings, orders
.out/spike_shsjson shortest .out/gt/doubles.tsv          # std's formatter against Java's
jvm/epoch_order.sh 30               # member order of ApplicationAttemptInfo over 30 JVM launches

# Item 3, from the repository root, after eval/parity/shs_capture.py has run:
python3 -I spikes/shsjson/tools/export_model.py SLUG...
spikes/shsjson/.out/spike_shsjson models spikes/shsjson/.out/models/SLUG spikes/shsjson/.out/blood/SLUG
spikes/shsjson/jvm/run.sh SLUG...
python3 -I spikes/shsjson/tools/compare.py SLUG...

# Item 4
nice /usr/bin/time -l .out/spike_shsjson bench 1000000 > /dev/null
```

`tools/gen_pow10.py` regenerates `pow10_table.blood` from its definition.
Everything generated lives in `.out/`, which is gitignored. Captures contain
log content, so nothing under `.out/` may be committed.

## What the History Server does

`JacksonMessageWriter` builds one `ObjectMapper` with these settings, read
from the Spark 4.1.4 bytecode with `javap`:

- `DefaultScalaModule`, `SerializationFeature.INDENT_OUTPUT`, and
  `setDefaultPropertyInclusion(NON_ABSENT)`.
- `setDateFormat` with `SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'GMT'",
  Locale.US)` over `Calendar.getInstance(new SimpleTimeZone(0, "GMT"))`. This
  also turns off `WRITE_DATES_AS_TIMESTAMPS`.
- `writeValue(OutputStream, value)`, so output goes through
  `UTF8JsonGenerator`. No other feature is changed.

A scan of every class in `org.apache.spark.status.api.v1` (core and SQL)
found no `float`, `Float`, `java.math.BigDecimal` or `scala.math.BigDecimal`
field. Doubles occur only in `IndexedSeq[Double]` (quantiles and
distributions) and in `TaskResourceRequest.amount`. Everything else numeric is
`Int` or `Long`.

## Verdict per item

### 1. Number formatting: works, 0 mismatches in 1,250,877 doubles

`jdouble.blood` implements Java's `Double.toString` as specified since JDK 19,
which Jackson 2.21 calls unchanged (the JVM confirmed Jackson's output equals
`Double.toString` in all 1,250,877 cases, quoted for NaN and infinities). It
is the Schubfach method, written from Giulietti's paper and the Javadoc rule,
with integer arithmetic only: `std.u64.mul_hi` and `std.u64.wrapping_mul` for
the 128-bit products, and a 617-entry table of 126-bit powers of ten that
`tools/gen_pow10.py` computes from its definition with exact integers.

The ground truth sample, all generated in the JVM from a fixed seed:

| Group | Count |
| --- | --- |
| Edge cases: ±0, ±`MIN_VALUE`, `MIN_NORMAL`, `MAX_VALUE`, ±infinity, five NaN bit patterns, the plain and scientific thresholds (`1.0E-3`, `1.0E7` and their neighbours), `1.0E23`, `2^53 + 1`. | 49 |
| Every power of two from 2^-1074 to 2^1023 with both neighbours. | 6,294 |
| Every power of ten from 1E-324 to 1E308 with both neighbours and the negative. | 2,532 |
| The 2,000 smallest subnormals. | 2,000 |
| Integers 0 to 20,000 and their halves. | 40,002 |
| Uniform random 64-bit patterns. | 400,000 |
| Random decimals of 1 to 17 digits at any exponent, with neighbours of one in four. | 450,000 |
| Random integral values as doubles (metric-like). | 150,000 |
| Random values in [0, 1) times 10^-12 to 10^15. | 150,000 |
| Ratios of small integers. | 50,000 |
| **Total** | **1,250,877** |

Results:

| Check | Count | Mismatches |
| --- | --- | --- |
| Blood against Jackson, doubles. | 1,250,877 | **0** |
| Blood against Jackson, longs and ints (including `Long.MIN_VALUE`). | 200,010 | **0** |
| Negative control: 12 deliberately corrupted expected values. | 1,250,877 | 12, as planted. |
| `std.text.push_f64_shortest` significant digits against Java's. | 1,236,402 finite | 3,840 |
| The Python prototype's `java_double`. | 1,250,877 | 3,840 |

Java's rule differs from a plain shortest round trip in one place: when the
shortest decimal has one digit, Java chooses among one- and two-digit decimals
the one closest to the value. So `Double.MIN_VALUE` prints `4.9E-324`, not
`5.0E-324`, and 2 × `MIN_VALUE` prints `9.9E-324`. Both std's formatter and the
prototype pick the plain shortest, and std's notation also differs
(`5e-324`, `1e16`, plain up to 16 integer digits), so neither can be used.

The formatter verifies 1.25 million doubles, including reading the 68 MB
ground-truth file, in 0.19 s of user time.

### 2. Strings, dates, absent values, map order and pretty-printing: works

#### Strings: 0 mismatches in 1,164,113

`jstr.blood` writes what `UTF8JsonGenerator` writes. The ground truth covered
every Unicode scalar value alone, every value below U+0800 between other
characters, and 50,000 random mixed strings:

- `"` and `\` are escaped; BS, TAB, LF, FF and CR use `\b \t \n \f \r`.
- Every other byte below 0x20 is `\u00XX` with **upper-case** hex.
- DEL, `/`, U+2028, U+2029 and everything else up to U+FFFF are raw UTF-8.
- Every character above U+FFFF is written as an escaped **surrogate pair**,
  for example U+1116E as `\uD804\uDD6E`, because
  `COMBINE_UNICODE_SURROGATES_IN_UTF8` is off by default.
- A lone surrogate in a Java string is written as one escape (`\uD800`), not
  an error. A Blood `str` cannot hold one.

The prototype writes control characters with lower-case hex and supplementary
characters as raw UTF-8, so it fails 1,091,718 of these strings. No captured
History Server body contains either, which is why U3's parity run did not see
it.

#### Dates: 0 mismatches in 603,634

`jdate.blood` reproduces `SimpleDateFormat` over Java's hybrid
`GregorianCalendar` for every epoch millisecond in the `i64` range:

- Dates before 1582-10-15 use the Julian calendar: one millisecond before the
  cutover is `1582-10-04T23:59:59.999GMT`.
- `yyyy` is the year of the era, padded to four digits and never truncated:
  1 BC prints `0001`, and `Long.MIN_VALUE` prints
  `292269055-12-02T16:47:04.192GMT`.
- Negative milliseconds floor towards the past: -1 is
  `1969-12-31T23:59:59.999GMT`.

The sample held 32 edge cases, the 2,001 days around the cutover, 1,601 days
around year 1, and 600,000 random values over four ranges up to the full
`i64` range. The prototype fails 189,153 of them: Python's `datetime` refuses
years outside 1 to 9999 and has no Julian calendar.

#### Absent and null

The JVM probes (`.out/gt/probes.txt`) settle the inclusion rules:

- In a case class, `None` and `null` members are both left out.
- An array keeps `null` elements: `[ 1, null, "a" ]`.
- A `Map` leaves out `null` values but writes `None` as `null`. No v1 type has
  an `Option`-valued map, so this does not arise.
- NaN in a `double[]` or `IndexedSeq[Double]` is the string `"NaN"`.

The serialiser therefore never writes `null` for a member: the caller skips
the key.

#### Scala collection order: 0 mismatches in 14,500 cases

`scala_order.blood` computes the order of every collection whose order reaches
output, checked against the real Scala 2.13.17 library:

| Collection | Where it occurs | Cases | Mismatches |
| --- | --- | --- | --- |
| `immutable.Map[Long, _]` | `tasks` in stage details. | 4,000 (1 to 3,000 keys, including negative and above 2^31). | 0 |
| `immutable.Map[Int, _]` | Internal maps keyed by ID. | 1,500 | 0 |
| `immutable.Map[String, _]` | `executorSummary`, `killedTasksSummary`, resources. | 3,000 (including non-ASCII and supplementary characters). | 0 |
| `mutable.HashMap[Long, _]` | Accumulator order. | 2,000 (up to 2,000 keys, across table resizes). | 0 |
| `JsonProtocol.mapFromJson` | `executorLogs`, `attributes`. | 4,000, built through the same `properties().asScala.map(...).toMap` call chain that the Spark 4.1.4 bytecode shows. | 0 |

A negative control that swapped two keys in 14 cases was caught 14 times.

#### Pretty-printing

The History Server pretty-prints. `writer.blood` streams Jackson's
`DefaultPrettyPrinter` layout: objects one member per line at two spaces per
enclosing object, arrays inline as `[ a, b ]`, `{ }` and `[ ]` when empty,
arrays adding no indentation, and no final newline. The JVM's nested probe
document is reproduced exactly by a unit test.

### 3. Real History Server responses: works

`tools/export_model.py` asks the prototype for every JSON response that the
History Server answered in U3's captures, and writes its data model with raw
values: dates as epoch milliseconds, doubles as IEEE 754 bits, absent
members marked, and Scala maps marked by kind. Maps of more than four entries,
and maps from JSON objects, are shuffled with a fixed seed so that the
serialiser has to compute Scala's order itself. The Blood serialiser and the
JVM (Jackson 2.21.2 and Scala 2.13.17 building the same values) each
serialise every model, and `tools/compare.py` compares all four bodies.

The task asked for five responses. The run covers all 36 inputs the History
Server loaded: 13,210 bodies. Between them they hold:

- 680,504 doubles, 52,747 dates and 120,599 absent members.
- 3,961 `tasks` maps, 907 of them with more than four entries.
- 12,891 other string-keyed Scala maps, 17 of them with more than four entries.
- 34,898 maps from `mapFromJson`, 40 of them with more than four entries.

| Comparison | Equal |
| --- | --- |
| Blood against the JVM on the same model. | **13,210 of 13,210.** |
| Blood against the History Server, byte for byte. | **12,981 (98.27%).** |
| Blood against the History Server after N1 or N2 (clock and filesystem values). | 188 more. |
| Blood against the History Server after N1 and the member order of the three `*Epoch` fields. | 41 more. |
| Differ otherwise. | **0.** |

The JVM, given the same models, matches the History Server in exactly the same
12,981 responses, so every remaining difference is in the data, not the
serialiser. The per-input table is in `.out/compare-all.md`.

One exporter mistake surfaced and was fixed: `processLogs` was first marked as
a `mapFromJson` map, but Spark decodes `SparkListenerMiscellaneousProcessAdded`
with an ordinary object mapper, so its logs keep JSON order.

#### Member order that the History Server does not fix

`ApplicationAttemptInfo` has three properties that come from getters, not
fields: `startTimeEpoch`, `endTimeEpoch` and `lastUpdatedEpoch`. Jackson puts
getter-only properties after the fields in the order
`Class.getDeclaredMethods()` returns them, and HotSpot does not keep that
order stable between JVM launches:

- Across U3's 36 History Server containers, the three appeared in three
  different orders: end, last updated, start (31 inputs); start, end, last
  updated (4); last updated, start, end (1).
- `jvm/epoch_order.sh` serialised Spark 4.1.4's own `ApplicationAttemptInfo`
  in 30 fresh JVMs: 25 gave last updated, start, end; 5 gave start, end, last
  updated. The reflection order printed alongside matched each time.

No other v1 class has getter-only properties (the `is*` methods are field
accessors). This affects `/applications`, `/applications/[app-id]` and
`/applications/[app-id]/[attempt-id]` only.

U3 did not see this, because `eval/parity/diff.py` compares normalised bodies
as parsed dictionaries, which ignore member order. Its 41 affected responses
were counted under N1, since `lastUpdated` also differed in each of them.
`docs/shs-compatibility.md` states that member order is never normalised, so
the contract and the harness both need a change; ADR 0006 proposes it.

### 4. Performance: works, constant memory

`spike_shsjson bench N` streams a `taskList` of N `TaskData` elements with the
exact Spark 4.1.4 field set, draining the writer to stdout every 64 KiB. The
release build gave these results for one million elements:

| Measure | Result |
| --- | --- |
| Output | 1,703,166,672 bytes. |
| Wall time to `/dev/null`, three runs | 1.68 s, 1.67 s, 1.63 s: about 1.0 GB/s, or 600,000 elements per second. |
| Wall time through a pipe to `wc -c` | 2.35 s. |
| Peak resident set | 2,211,840 bytes in every run. |
| Peak memory footprint | 1,278,336 bytes. |
| Heap allocations while serialising | 2 for the whole document (the writer's container stack); 1 for one element. |

Memory does not depend on the document's size. A 100,000-element output
parses as JSON with the expected first and last task IDs.

## Blood traps hit

These cost time and are worth knowing:

- **Returning a sub-slice of a slice parameter.** `fn field(line: [u8], ..) ->
  view [u8] from { line }` was still refused with `view_escapes`. Returning the
  bounds as `(u64, u64)` and slicing at the call site works.
- **`.to_owned()` on a `str` slice.** `s[a..b]` is already an owned `str`
  unless the expected type is `view str`, so `.to_owned()` is refused; write
  `let x: str = s[a..b]`.
- **`std.text.push_f64_shortest` is not Java's formatter.** It differs in
  notation and in 3,840 subnormal digit choices (above).
- **No trap in the arithmetic.** `std.u64.mul_hi`, `std.u64.wrapping_mul`,
  `rotate_left`, per-function `@overflow(wrap)` for the 32-bit hashes, `\u{…}`
  escapes in literals and `str` auto-borrowing to `[u8]` all behaved as
  documented. The one overflow risk found by reading, `days * 86_400_000` at
  `i64::MIN`, was removed before it ran: `floor_mod` avoids the multiplication.

Two traps were outside Blood: Docker's file share once served a truncated copy
of a file written a moment before (rerunning fixed it), and zsh neither splits
unquoted variables nor sends `2>&1 >/dev/null` where bash would.

## Gaps

- **Lone surrogates.** Spark's parser accepts `\uD800` in an event log and the
  History Server echoes it as `\uD800`. The product reader refuses such logs
  (`Surrogates.Reject`, ADR 0002), and a Blood `str` cannot carry one. ADR 0006
  recommends keeping such strings as raw JSON text and transcoding at output.
- **Text the captures never exercise.** No captured body contains a non-ASCII
  character, so supplementary characters and their surrogate-pair escapes are
  proved only by the JVM ground truth. The serialiser is the same code.
- **Platform.** Linux x86-64 was not measured.
- **The data model is the prototype's.** Item 3 proves the serialiser, not
  replay: the values come from the Python prototype, exactly as U3 checked it.

## Files

The spike consists of these files:

| File | Purpose |
| --- | --- |
| `jdouble.blood`, `pow10_table.blood` | Java's `Double.toString` and the generated power-of-ten table. |
| `jstr.blood` | Jackson's string escaping. |
| `jdate.blood` | The History Server's date format over the hybrid calendar. |
| `scala_order.blood` | Scala 2.13 map and set iteration order, and the hashes behind it. |
| `writer.blood` | The streaming pretty-printing writer. |
| `model.blood` | Reads the typed model and drives the writer. |
| `main.blood` | `verify`, `shortest`, `models` and `bench` commands. |
| `*_tests.blood` | 12 tests with vectors taken from the JVM. |
| `jvm/GroundTruth.java`, `jvm/run.sh`, `jvm/jars.sh` | JVM ground truth in the pinned containers. |
| `jvm/EpochOrder.java`, `jvm/epoch_order.sh` | The member-order experiment. |
| `tools/gen_pow10.py` | Generates `pow10_table.blood`. |
| `tools/export_model.py`, `tools/compare.py` | Item 3: export the prototype's models and compare four serialisations. |
