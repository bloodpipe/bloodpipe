// JVM ground truth for the SQL metric texts of the History Server (slice 001b
// task T002; research R20): Spark 4.1.4's own Utils.msDurationToString,
// Utils.bytesToString and MetricUtils.stringValue, called from the spark-core
// jar of the pinned Spark image. Run only inside that image (see run.sh),
// with no network.
//
//   java SparkFormats OUTDIR
//
// Writes, under OUTDIR:
//   sqlformats.tsv  kind, input, Spark's text (hex of its UTF-8 bytes)
// where kind is `ms` (msDurationToString of a long), `bytes` (bytesToString
// of a long) or `metric` (stringValue of a metric type, the values and the
// max-metrics array, written as TYPE|v1,v2,...|m1,m2,m3,m4).

import org.apache.spark.util.MetricUtils;
import org.apache.spark.util.Utils;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class SparkFormats {
    static final long SEED = 20261231L;
    static final char[] HEX = "0123456789abcdef".toCharArray();

    static String hex(String s) {
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        char[] c = new char[b.length * 2];
        for (int i = 0; i < b.length; i++) {
            c[2 * i] = HEX[(b[i] >> 4) & 15];
            c[2 * i + 1] = HEX[b[i] & 15];
        }
        return new String(c);
    }

    static long n;

    static void ms(Writer w, long v) throws IOException {
        w.write("ms\t" + v + "\t" + hex(Utils.msDurationToString(v)) + "\n");
        n++;
    }

    static void bytes(Writer w, long v) throws IOException {
        w.write("bytes\t" + v + "\t" + hex(Utils.bytesToString(v)) + "\n");
        n++;
    }

    static String join(long[] xs) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < xs.length; i++) {
            if (i > 0) sb.append(',');
            sb.append(xs[i]);
        }
        return sb.toString();
    }

    static void metric(Writer w, String type, long[] values, long[] max) throws IOException {
        w.write("metric\t" + type + "|" + join(values) + "|" + join(max) + "\t" + hex(MetricUtils.stringValue(type, values, max)) + "\n");
        n++;
    }

    public static void main(String[] args) throws Exception {
        String dir = args[0];
        SplittableRandom r = new SplittableRandom(SEED);
        try (Writer w = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(dir + "/sqlformats.tsv"), StandardCharsets.UTF_8), 1 << 20)) {
            long[] msEdges = {0, 1, 999, 1000, 1049, 1050, 1051, 59_949, 59_950, 59_999, 60_000, 89_999, 3_599_999,
                3_600_000, 3_617_999, 3_618_000, 16_777_215, 16_777_216, 16_777_217, 16_777_219, 33_554_433,
                86_400_000, 1L << 31, 1L << 40, Long.MAX_VALUE, Long.MAX_VALUE - 1};
            for (long v : msEdges) ms(w, v);
            for (long v = 0; v < 5_000; v++) ms(w, v * 37);
            for (int i = 0; i < 50_000; i++) {
                ms(w, r.nextLong(0, 1L << (1 + r.nextInt(62))));
            }
            // Halfway cases of %.1f and %.2f.
            for (long k = 0; k < 2_000; k++) {
                ms(w, 1_000 + k * 100 + 50);
                ms(w, 60_000 + k * 6_000 + 3_000);
                ms(w, 3_600_000 + k * 36_000 + 18_000);
            }
            long[] byteEdges = {0, 1, 1023, 1024, 2047, 2048, 2049, (1L << 20) - 1, 1L << 20, 2L << 20, (2L << 20) - 1,
                1L << 30, 2L << 30, 1L << 40, 2L << 40, 1L << 50, 2L << 50, 1L << 60, (1L << 60) + 1, 2L << 60,
                Long.MAX_VALUE, Long.MAX_VALUE - 1, 9_007_199_254_740_993L, 1_152_921_504_606_846_975L,
                2_305_843_009_213_693_951L, 2_305_843_009_213_693_952L, 3_458_764_513_820_540_928L, -1, -1024, Long.MIN_VALUE};
            for (long v : byteEdges) bytes(w, v);
            for (int i = 0; i < 50_000; i++) bytes(w, r.nextLong(0, 1L << (1 + r.nextInt(62))));
            for (int i = 0; i < 5_000; i++) bytes(w, r.nextLong());
            for (long k = 0; k < 2_000; k++) {
                bytes(w, 2048 + k * 1024 / 10 + 51);
                bytes(w, (2L << 20) + k * (1L << 20) / 20);
            }
            String[] types = {"sum", "size", "timing", "nsTiming", "average"};
            for (int i = 0; i < 20_000; i++) {
                String t = types[r.nextInt(types.length)];
                int nv = r.nextInt(8);
                long[] vs = new long[nv];
                for (int j = 0; j < nv; j++) {
                    int k = r.nextInt(10);
                    vs[j] = k == 0 ? -1 : k == 1 ? 0 : r.nextLong(0, 1L << (1 + r.nextInt(k < 8 ? 40 : 58)));
                }
                long[] max = r.nextInt(4) == 0 ? new long[0]
                    : new long[] {nv > 0 ? vs[r.nextInt(nv)] : 0, r.nextInt(100), r.nextInt(3), r.nextLong(0, 100_000)};
                metric(w, t, vs, max);
            }
        }
        try (Writer s = new OutputStreamWriter(new FileOutputStream(dir + "/sqlformats-summary.txt"), StandardCharsets.UTF_8)) {
            s.write("java.version " + System.getProperty("java.version") + "\n");
            s.write("formats " + n + "\n");
        }
    }
}
