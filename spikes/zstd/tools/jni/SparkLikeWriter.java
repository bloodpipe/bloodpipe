// Writes synthetic Spark-shaped event logs through the same stream chain that
// Spark 4.1.0 uses for event logs (EventLogFileWriters.initLogFile plus
// ZStdCompressionCodec.compressedContinuousOutputStream), so the compressed
// bytes have the frame layout zstd-jni 1.5.7-6 produces for Spark.
//
// Chain: FileOutputStream -> ZstdOutputStreamNoFinalizer(level 1, workers 0,
// closeFrameOnFlush true, RecyclingBufferPool) -> BufferedOutputStream(32 KiB,
// spark.io.compression.zstd.bufferSize) -> BufferedOutputStream(100 KiB,
// spark.eventLog.buffer.kb) -> PrintWriter(OutputStreamWriter(UTF-8)).
//
// Flush points follow EventLoggingListener: task and stage-submitted events do
// not flush; stage-completed, job and application events do.
//
// Usage: java SparkLikeWriter MODE OUT.zstd [PLAIN_OUT] [TARGET_BYTES]
//   MODE: tiny | small | big | noflush | empty | doubleflush
// The events are synthetic. No real log content is used.

import com.github.luben.zstd.RecyclingBufferPool;
import com.github.luben.zstd.ZstdOutputStreamNoFinalizer;

import java.io.BufferedOutputStream;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.nio.charset.StandardCharsets;

public final class SparkLikeWriter {
    private static long seed = 0x2545F4914F6CDD1DL;

    private static long next(long bound) {
        seed ^= seed << 13;
        seed ^= seed >>> 7;
        seed ^= seed << 17;
        return Math.floorMod(seed, bound);
    }

    private static final class Sink {
        final PrintWriter writer;
        final PrintWriter plain;
        long bytes;

        Sink(PrintWriter writer, PrintWriter plain) {
            this.writer = writer;
            this.plain = plain;
        }

        void line(String s, boolean flush) {
            writer.println(s);
            if (plain != null) plain.println(s);
            bytes += s.getBytes(StandardCharsets.UTF_8).length + 1;
            if (flush) writer.flush();
        }
    }

    private static String taskEnd(int stage, long task, long launch) {
        long dur = 200 + next(5000);
        long shuffleLocal = next(1 << 20);
        long shuffleRemote = next(1 << 22);
        return "{\"Event\":\"SparkListenerTaskEnd\",\"Stage ID\":" + stage
            + ",\"Stage Attempt ID\":0,\"Task Type\":\"ShuffleMapTask\","
            + "\"Task End Reason\":{\"Reason\":\"Success\"},"
            + "\"Task Info\":{\"Task ID\":" + task + ",\"Index\":" + (task % 200)
            + ",\"Attempt\":0,\"Partition ID\":" + (task % 200)
            + ",\"Launch Time\":" + launch + ",\"Executor ID\":\"" + (1 + next(8))
            + "\",\"Host\":\"host-" + next(8) + ".example.invalid\",\"Locality\":\"PROCESS_LOCAL\","
            + "\"Speculative\":false,\"Getting Result Time\":0,\"Finish Time\":" + (launch + dur)
            + ",\"Failed\":false,\"Killed\":false,\"Accumulables\":[]},"
            + "\"Task Executor Metrics\":{\"JVMHeapMemory\":0,\"JVMOffHeapMemory\":0},"
            + "\"Task Metrics\":{\"Executor Deserialize Time\":" + next(50)
            + ",\"Executor Deserialize CPU Time\":" + next(50_000_000)
            + ",\"Executor Run Time\":" + dur + ",\"Executor CPU Time\":" + next(dur * 1_000_000L + 1)
            + ",\"Peak Execution Memory\":" + next(1L << 26) + ",\"Result Size\":" + next(4096)
            + ",\"JVM GC Time\":" + next(100) + ",\"Result Serialization Time\":" + next(3)
            + ",\"Memory Bytes Spilled\":0,\"Disk Bytes Spilled\":0,"
            + "\"Shuffle Read Metrics\":{\"Remote Blocks Fetched\":" + next(200)
            + ",\"Local Blocks Fetched\":" + next(200) + ",\"Fetch Wait Time\":" + next(20)
            + ",\"Remote Bytes Read\":" + shuffleRemote + ",\"Remote Bytes Read To Disk\":0,"
            + "\"Local Bytes Read\":" + shuffleLocal + ",\"Total Records Read\":" + next(100000)
            + "},\"Shuffle Write Metrics\":{\"Shuffle Bytes Written\":" + next(1 << 22)
            + ",\"Shuffle Write Time\":" + next(10_000_000) + ",\"Shuffle Records Written\":" + next(100000)
            + "},\"Input Metrics\":{\"Bytes Read\":" + next(1 << 24) + ",\"Records Read\":" + next(100000)
            + "},\"Output Metrics\":{\"Bytes Written\":0,\"Records Written\":0},"
            + "\"Updated Blocks\":[]}}";
    }

    private static String taskStart(int stage, long task, long launch) {
        return "{\"Event\":\"SparkListenerTaskStart\",\"Stage ID\":" + stage
            + ",\"Stage Attempt ID\":0,\"Task Info\":{\"Task ID\":" + task
            + ",\"Index\":" + (task % 200) + ",\"Attempt\":0,\"Launch Time\":" + launch
            + ",\"Executor ID\":\"" + (1 + next(8)) + "\",\"Speculative\":false}}";
    }

    private static int tasksPerStage = 200;

    private static void app(Sink s, long target, int maxJobs) {
        long t = 1_700_000_000_000L;
        s.line("{\"Event\":\"SparkListenerLogStart\",\"Spark Version\":\"4.1.0\"}", true);
        s.line("{\"Event\":\"SparkListenerApplicationStart\",\"App Name\":\"synthetic\","
            + "\"App ID\":\"app-00000000000000-0000\",\"Timestamp\":" + t + ",\"User\":\"synthetic\"}", true);
        int stage = 0;
        long task = 0;
        int job = 0;
        while ((target > 0 && s.bytes < target) || (target <= 0 && job < maxJobs)) {
            s.line("{\"Event\":\"SparkListenerJobStart\",\"Job ID\":" + job
                + ",\"Submission Time\":" + t + ",\"Stage IDs\":[" + stage + "," + (stage + 1) + "]}", true);
            for (int k = 0; k < 2; k++) {
                s.line("{\"Event\":\"SparkListenerStageSubmitted\",\"Stage Info\":{\"Stage ID\":" + stage
                    + ",\"Stage Attempt ID\":0,\"Number of Tasks\":" + tasksPerStage + "}}", false);
                for (int i = 0; i < tasksPerStage; i++) {
                    long launch = t + next(1000);
                    s.line(taskStart(stage, task, launch), false);
                    s.line(taskEnd(stage, task, launch), false);
                    task++;
                }
                t += 6000;
                s.line("{\"Event\":\"SparkListenerStageCompleted\",\"Stage Info\":{\"Stage ID\":" + stage
                    + ",\"Stage Attempt ID\":0,\"Submission Time\":" + (t - 6000)
                    + ",\"Completion Time\":" + t + "}}", true);
                stage++;
            }
            s.line("{\"Event\":\"SparkListenerJobEnd\",\"Job ID\":" + job + ",\"Completion Time\":" + t
                + ",\"Job Result\":{\"Result\":\"JobSucceeded\"}}", true);
            job++;
        }
        s.line("{\"Event\":\"SparkListenerApplicationEnd\",\"Timestamp\":" + (t + 1000) + "}", true);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        OutputStream dstream = new FileOutputStream(args[1]);
        OutputStream cstream = new BufferedOutputStream(
            new ZstdOutputStreamNoFinalizer(dstream, RecyclingBufferPool.INSTANCE)
                .setLevel(1)
                .setWorkers(0)
                .setCloseFrameOnFlush(true),
            32 * 1024);
        OutputStream bstream = new BufferedOutputStream(cstream, 100 * 1024);
        PrintWriter writer = new PrintWriter(new OutputStreamWriter(bstream, StandardCharsets.UTF_8));
        PrintWriter plain = null;
        if (args.length > 2 && !args[2].equals("-")) {
            plain = new PrintWriter(new OutputStreamWriter(
                new BufferedOutputStream(new FileOutputStream(args[2]), 1 << 20), StandardCharsets.UTF_8));
        }
        long target = args.length > 3 ? Long.parseLong(args[3]) : 0L;
        Sink s = new Sink(writer, plain);
        switch (mode) {
            case "small":
                app(s, 0, 3);
                break;
            case "tiny":
                tasksPerStage = 12;
                app(s, 0, 1);
                break;
            case "big":
                app(s, target, 0);
                break;
            case "noflush":
                for (int i = 0; i < 2000; i++) s.line(taskStart(0, i, 1_700_000_000_000L + i), false);
                break;
            case "empty":
                break;
            case "doubleflush":
                s.line("{\"Event\":\"SparkListenerLogStart\",\"Spark Version\":\"4.1.0\"}", true);
                writer.flush();
                writer.flush();
                break;
            default:
                throw new IllegalArgumentException("unknown mode " + mode);
        }
        writer.close();
        if (plain != null) plain.close();
        System.out.println(mode + " decoded_bytes=" + s.bytes);
    }
}
