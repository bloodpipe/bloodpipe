#!/usr/bin/env python3
"""Independent reference reducer for Bloodpipe's test oracle.

A small, readable implementation of brief sections 7, 10 and 11, as clarified
by slice 001a (specs/001-analyse-plain-log), slice 002
(specs/002-rolling-and-compressed) and slice 003
(specs/003-findings-and-diff: spec.md, data-model.md and contracts/), for one
Spark listener JSON Lines log per input: a plain or compressed file, a Spark
v2 rolling directory, a Databricks rollover set, or a ZIP archive holding one
of these. It emits the `analyse` envelope in the full, `--summary` and
`--fields` views, with `--strict`, and the `diff` envelope in the same three
views, with `--strict`, the order of work of slice 003's contracts/cli.md,
and usage errors; and slice 005's `check` (specs/005-check: spec.md POL-01 to
POL-15, data-model.md and contracts/), which is `diff` plus a policy. Every
command emits schema 1.4 (slice 011 adds `efficiency` and `efficiency_deltas`
in 1.3; slice 005 adds `check` in 1.4).

Python 3 standard library only. It shares no code with Bloodpipe or with any
existing Spark log or ZIP parser: the ZIP reader below parses the central
directory itself and uses only `zlib` for Deflate, and the codec decoders in
oracle/streams.py are written from each format's description. Where the spec leaves a
reading open, the choice is listed in oracle/OPEN-QUESTIONS.md as "OQ-n".

Usage:
    python3 -I oracle/reduce.py analyse [--top N] [--summary | --fields NAMES] [--strict] [--] PATH
    python3 -I oracle/reduce.py diff [--json] [--strict] [--summary | --fields NAMES] [--] BASELINE CANDIDATE
    python3 -I oracle/reduce.py check [--json] [--strict] [--summary | --fields NAMES] [--comparable] LIMIT... [--] BASELINE CANDIDATE

Output is always the JSON envelope (JSON mode is implied), except that a
`diff` usage error without `--json` before `--` prints nothing, as text mode
writes its usage error to stderr only (so for `check`). `diff` and `check`
exit with the command's exit code (0, 2, 3, 4, 5 or 6); `analyse` exits 0 whatever its status, as callers
compare the document only.
"""

import json
import os
import re
import stat
import struct
import sys
import zlib
from decimal import Decimal
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streams  # noqa: E402

SCHEMA_VERSION = "1.4"
TOOL_VERSION = "0.2.1"

# data-model.md Limits.
MAX_LINE_BYTES = 16 * 1024 * 1024
MAX_DEPTH = 128
MAX_INPUT_BYTES = 64 * 1024 ** 3
MAX_DECODED_BYTES = 64 * 1024 ** 3
MAX_ARCHIVE_ENTRIES = 10000
MAX_CENTRAL_DIRECTORY_BYTES = 16 * 1024 * 1024
MAX_MEMBER_NAME_BYTES = 1024
MAX_SEGMENTS = 10000
MAX_DIRECTORY_ENTRIES = 32768
MAX_ENTRY_NAME_BYTES = 1024
MAX_INDEX = 2 ** 63 - 1
MAX_JOBS = 100000
MAX_STAGE_ATTEMPTS = 100000
MAX_TASK_ENDS = 10000000
MAX_TASK_STARTS = 10000000
MAX_FINDINGS = 50
MAX_WARNING_GROUPS = 50
MAX_SLOW_TASKS = 5
MAX_VERSION_BYTES = 64
MAX_IDENTITY_BYTES = 1024
MAX_SETTING_BYTES = 32
U64_MAX = 2 ** 64 - 1
U128_MAX = 2 ** 128 - 1
SUMMARY_STAGES = 3
# Slice 003 data-model.md Limits (additions).
DIFF_ROWS = 5
SHUFFLE_TAIL_MIN_READERS = 10
SHUFFLE_TAIL_FACTOR = 5
SHUFFLE_TAIL_THRESHOLD_BYTES = 268435456

METRIC_KEYS = [
    "executor_run_ms", "jvm_gc_ms", "input_bytes", "shuffle_read_bytes",
    "shuffle_write_bytes", "disk_spill_bytes", "memory_spill_bytes",
    "max_task_peak_execution_bytes",
]

SETTING_KEYS = [
    "spark.memory.fraction", "spark.memory.storageFraction",
    "spark.sql.shuffle.partitions", "spark.default.parallelism",
    "spark.executor.memory", "spark.executor.cores", "spark.executor.instances",
    "spark.driver.memory", "spark.speculation", "spark.sql.adaptive.enabled",
    "spark.dynamicAllocation.enabled",
]

RESULT_KEYS = [
    "source", "settings", "coverage", "runtime_ms", "jobs", "tasks", "metrics",
    "samples", "unmeasured_attempts", "stage_count", "stages_omitted", "stages",
    "findings_omitted", "findings",
    # Slice 003 data-model.md AnalyseAdditions, after findings.
    "wall_time", "task_time", "counters", "counter_samples",
    # Slice 011 data-model.md, after counter_samples.
    "efficiency",
]

# Slice 003 data-model.md DiffResult, in order.
DIFF_KEYS = ["baseline", "candidate", "comparability", "reasons", "settings_changes", "deltas",
             "efficiency_deltas"]
# Slice 011 data-model.md "Efficiency keys": (key, numerator source, scale).
EFFICIENCY = [
    ("wall_ms_per_input_gb", ("runtime_ms",), 10 ** 9),
    ("executor_run_ms_per_input_gb", ("metrics", "executor_run_ms"), 10 ** 9),
    ("executor_cpu_ms_per_input_gb", ("counters", "executor_cpu_ns"), 10 ** 3),
    ("shuffle_read_bytes_per_input_byte", ("metrics", "shuffle_read_bytes"), 1),
    ("shuffle_write_bytes_per_input_byte", ("metrics", "shuffle_write_bytes"), 1),
    ("disk_spill_bytes_per_input_byte", ("metrics", "disk_spill_bytes"), 1),
]
WALL_KEYS = ["stage_covered_ms", "outside_stages_ms", "busy_ms", "idle_ms",
             "job_without_task_ms", "no_job_ms"]
# Slice 003 data-model.md Delta, Keys.
DELTA_KEYS = ["runtime_ms"] + METRIC_KEYS + WALL_KEYS
# Which untimed counts make each wall-time delta UNTIMED_INTERVALS (data-model.md Delta).
UNTIMED_FOR = {
    "stage_covered_ms": ("untimed_stage_attempts",),
    "outside_stages_ms": ("untimed_stage_attempts",),
    "busy_ms": ("untimed_task_attempts",),
    "idle_ms": ("untimed_task_attempts",),
    "job_without_task_ms": ("untimed_task_attempts", "untimed_jobs"),
    "no_job_ms": ("untimed_task_attempts", "untimed_jobs"),
}

# Slice 003 data-model.md Counters, in emitted order: (key, parent, Spark field, aggregate).
# Parents: "top" is Task Metrics itself; "read" Shuffle Read Metrics; "push" its
# Push Based Shuffle; "write" Shuffle Write Metrics; "input" Input Metrics;
# "output" Output Metrics.
COUNTERS = [
    ("executor_deserialize_ms", "top", "Executor Deserialize Time", "sum"),
    ("executor_deserialize_cpu_ns", "top", "Executor Deserialize CPU Time", "sum"),
    ("executor_cpu_ns", "top", "Executor CPU Time", "sum"),
    ("result_size_bytes", "top", "Result Size", "sum"),
    ("result_serialization_ms", "top", "Result Serialization Time", "sum"),
    ("max_task_peak_on_heap_execution_bytes", "top", "Peak On Heap Execution Memory", "max"),
    ("max_task_peak_off_heap_execution_bytes", "top", "Peak Off Heap Execution Memory", "max"),
    ("shuffle_remote_blocks_fetched", "read", "Remote Blocks Fetched", "sum"),
    ("shuffle_local_blocks_fetched", "read", "Local Blocks Fetched", "sum"),
    ("shuffle_fetch_wait_ms", "read", "Fetch Wait Time", "sum"),
    ("shuffle_remote_bytes_read_to_disk", "read", "Remote Bytes Read To Disk", "sum"),
    ("shuffle_records_read", "read", "Total Records Read", "sum"),
    ("shuffle_remote_requests_ms", "read", "Remote Requests Duration", "sum"),
    ("push_corrupt_merged_block_chunks", "push", "Corrupt Merged Block Chunks", "sum"),
    ("push_merged_fetch_fallback_count", "push", "Merged Fetch Fallback Count", "sum"),
    ("push_merged_remote_blocks_fetched", "push", "Merged Remote Blocks Fetched", "sum"),
    ("push_merged_local_blocks_fetched", "push", "Merged Local Blocks Fetched", "sum"),
    ("push_merged_remote_chunks_fetched", "push", "Merged Remote Chunks Fetched", "sum"),
    ("push_merged_local_chunks_fetched", "push", "Merged Local Chunks Fetched", "sum"),
    ("push_merged_remote_bytes_read", "push", "Merged Remote Bytes Read", "sum"),
    ("push_merged_local_bytes_read", "push", "Merged Local Bytes Read", "sum"),
    ("push_merged_remote_requests_ms", "push", "Merged Remote Requests Duration", "sum"),
    ("shuffle_write_time_ns", "write", "Shuffle Write Time", "sum"),
    ("shuffle_records_written", "write", "Shuffle Records Written", "sum"),
    ("input_records_read", "input", "Records Read", "sum"),
    ("output_bytes_written", "output", "Bytes Written", "sum"),
    ("output_records_written", "output", "Records Written", "sum"),
]
COUNTER_KEYS = [c[0] for c in COUNTERS]

# data-model.md Approved keys: the 27 further Task Metrics counters (CNT-01),
# by parent object. With the nine reported ones, these are the 36 counters
# Spark 4.1.4 writes.
EXTRA_COUNTERS_TOP = [
    "Executor Deserialize Time", "Executor Deserialize CPU Time", "Executor CPU Time",
    "Peak On Heap Execution Memory", "Peak Off Heap Execution Memory", "Result Size",
    "Result Serialization Time",
]
EXTRA_COUNTERS_SHUFFLE_READ = [
    "Remote Blocks Fetched", "Local Blocks Fetched", "Fetch Wait Time",
    "Remote Bytes Read To Disk", "Total Records Read", "Remote Requests Duration",
]
EXTRA_COUNTERS_PUSH = [
    "Corrupt Merged Block Chunks", "Merged Fetch Fallback Count", "Merged Remote Blocks Fetched",
    "Merged Local Blocks Fetched", "Merged Remote Chunks Fetched", "Merged Local Chunks Fetched",
    "Merged Remote Bytes Read", "Merged Local Bytes Read", "Merged Remote Requests Duration",
]
EXTRA_COUNTERS_SHUFFLE_WRITE = ["Shuffle Write Time", "Shuffle Records Written"]
EXTRA_COUNTERS_INPUT = ["Records Read"]
EXTRA_COUNTERS_OUTPUT = ["Bytes Written", "Records Written"]

STANDOUT_METRICS = ["input_bytes", "shuffle_read_bytes", "shuffle_write_bytes",
                    "disk_spill_bytes", "memory_spill_bytes"]
STANDOUT_COUNTS = ["failed", "killed", "speculative"]

SETTING_RE = re.compile(
    r"((0|[1-9][0-9]{0,17})(\.[0-9]{1,9})?|[1-9][0-9]{0,17}([bB]|[kKmMgGtTpP][bB]?)"
    r"|[tT][rR][uU][eE]|[fF][aA][lL][sS][eE])")
VERSION_RE = re.compile(
    r"(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){1,3}(-[A-Za-z0-9]+([.-][A-Za-z0-9]+)*)?")
TESTED_SPARK_VERSIONS = {"3.5.10", "4.1.4"}

DBC_METADATA = "DBCEventLoggingListenerMetadata"
METADATA_EVENTS = {"SparkListenerLogStart", "SparkListenerEnvironmentUpdate", DBC_METADATA}
AMZN_RE = re.compile(r"-amzn-[0-9]+$")
I64_MIN, I64_MAX = -(2 ** 63), 2 ** 63 - 1
USED_EVENTS = METADATA_EVENTS | {
    "SparkListenerApplicationStart", "SparkListenerApplicationEnd",
    "SparkListenerJobStart", "SparkListenerJobEnd",
    "SparkListenerStageSubmitted", "SparkListenerStageCompleted",
    "SparkListenerTaskStart", "SparkListenerTaskEnd",
}
IGNORED_EVENTS = {
    "SparkListenerBlockManagerAdded", "SparkListenerBlockManagerRemoved",
    "SparkListenerUnpersistRDD", "SparkListenerExecutorAdded",
    "SparkListenerExecutorRemoved", "SparkListenerExecutorMetricsUpdate",
    "SparkListenerStageExecutorMetrics", "SparkListenerBlockUpdated",
    "SparkListenerResourceProfileAdded", "SparkListenerTaskGettingResult",
    "SparkListenerExecutorBlacklisted", "SparkListenerExecutorExcluded",
    "SparkListenerExecutorUnexcluded", "SparkListenerNodeExcluded",
    "SparkListenerNodeUnexcluded", "SparkListenerSpeculativeTaskSubmitted",
    "SparkListenerUnschedulableTaskSetAdded", "SparkListenerUnschedulableTaskSetRemoved",
    "SparkListenerMiscellaneousProcessAdded",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLAdaptiveExecutionUpdate",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLAdaptiveSQLMetricUpdates",
    "org.apache.spark.sql.execution.ui.SparkListenerDriverAccumUpdates",
}

SUCCESS_REASONS = {"Success"}
KILLED_REASONS = {"TaskKilled"}
FAILED_REASONS = {"ExceptionFailure", "FetchFailed", "ExecutorLostFailure", "TaskResultLost"}
OTHER_REASONS = {"TaskCommitDenied", "Resubmitted", "UnknownReason"}

CODEC_SIGNATURES = [
    b"\x28\xb5\x2f\xfd", b"\x1f\x8b", b"\x4c\x5a\x34\x42\x6c\x6f\x63\x6b",
    b"\x82\x53\x4e\x41\x50\x50\x59\x00", b"\x5a\x56",
]
ZIP_SIGNATURES = [b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"]
# Spark's codecName suffixes (slice 002 spec INV-02); any other suffix is ignored.
SUFFIX_CODECS = {"zstd": "zstd", "zst": "zstd", "lz4": "lz4", "lzf": "lzf", "snappy": "snappy",
                 "gz": "gzip"}
NESTED_SUFFIXES = (".zip", ".jar", ".tar", ".tgz", ".7z", ".rar")

# contracts/registry.md, typed by hand. Errors: code -> (exit, message).
ERRORS = {
    "USAGE": (2, "The command line is not valid. Run 'bloodpipe analyse --help' for usage."),
    "INPUT_NOT_FOUND": (3, "The input path does not exist."),
    "INPUT_UNREADABLE": (3, "The input cannot be read."),
    "UNSUPPORTED_INPUT": (3, "The input must be a regular local file or directory; devices, "
                             "standard input and URLs are not supported."),
    "UNSUPPORTED_FORMAT": (3, "The input is not a JSON Lines Spark event log."),
    "UNSUPPORTED_CODEC": (3, "This compression format is not supported."),
    "CODEC_CONFLICT": (3, "The file name and the content disagree about compression."),
    "UNSUPPORTED_ARCHIVE": (3, "The archive uses a ZIP feature this version does not support."),
    "UNSAFE_ARCHIVE_MEMBER": (3, "The archive holds a member with an unsafe name or type."),
    "UNSAFE_DIRECTORY_ENTRY": (3, "The input directory holds a link or a special file; only regular "
                                  "files are read."),
    "NESTED_ARCHIVE": (3, "The archive holds another archive; nested archives are not supported."),
    "AMBIGUOUS_ARCHIVE": (3, "The archive holds more than one event log; download or analyse "
                             "one application attempt at a time."),
    "UNSUPPORTED_LAYOUT": (3, "The input layout is not supported; give one event file, one rolling "
                              "or rollover directory, or a ZIP holding one."),
    "DUPLICATE_SEGMENT": (3, "The rolling log holds two files with the same segment number."),
    "AMBIGUOUS_ORDER": (3, "The order of the log's parts cannot be determined from their contents."),
    "CORRUPT_ARCHIVE": (3, "The archive is damaged."),
    "CORRUPT_STREAM": (3, "The compressed event data is damaged."),
    "NO_USABLE_EVENTS": (3, "The input holds no usable Spark listener events."),
    "MULTIPLE_APPLICATIONS": (3, "The input holds more than one application; analyse one "
                                 "application attempt at a time."),
    "AMBIGUOUS_APPLICATION": (3, "The input holds application starts that cannot be told apart."),
    "RESOURCE_LIMIT": (6, "A resource limit was reached; reduce the input or change the "
                          "documented build limits."),
    "ARITHMETIC_OVERFLOW": (6, "An exact counter exceeded its supported range."),
    "INTERNAL_ERROR": (1, "An unexpected internal error occurred."),
}
# Slice 003 contracts/registry.md, "USAGE message": the message names the command.
DIFF_USAGE_MESSAGE = "The command line is not valid. Run 'bloodpipe diff --help' for usage."
CHECK_USAGE_MESSAGE = "The command line is not valid. Run 'bloodpipe check --help' for usage."

# Warnings in registry row order: code -> (partial, located, meaning).
WARNINGS = {
    "INVALID_RECORD": (True, True, "A record is malformed or structurally invalid."),
    "OVERSIZED_RECORD": (True, True, "A record exceeds the 16 MiB line limit."),
    "TRUNCATED_RECORD": (True, True, "The last record is truncated."),
    "DUPLICATE_EVENT": (False, True, "A record exactly repeats an earlier one and was counted once."),
    "CONFLICTING_EVENT": (True, True, "A record conflicts with an earlier one for the same "
                                      "identity; the first was kept."),
    "UNKNOWN_TASK_END_REASON": (True, True, "A task ended for an unrecognised reason."),
    "UNCLASSIFIED_JOB_RESULT": (True, True, "A job ended with an unrecognised result."),
    "CONTRADICTORY_VERSION": (True, True, "The input names more than one Spark version."),
    "INVALID_VERSION": (False, True, "The Spark version is not a recognised version string."),
    "UNTESTED_VERSION": (False, True, "The Spark version is outside the tested matrix."),
    "LEGACY_ATTEMPT_ID": (False, True, "No record carries a stage attempt ID; every stage and "
                                       "task record was read as attempt 0."),
    "COMPACTED_SOURCE": (True, True, "The rolling log starts from a compacted file, which may have "
                                     "dropped events."),
    "MISSING_SEGMENT": (True, True, "A segment of the rolling log is missing."),
    "ISOLATED_SEGMENT": (True, True, "The input is one segment of a rolling log, read without the rest "
                                     "of its directory."),
    "TRUNCATED_STREAM": (True, True, "The compressed stream ends early; the last decoded data was read."),
    "CORRUPT_STREAM_DATA": (True, True, "The compressed data is damaged after valid records; replay "
                                        "stopped there."),
    "MISSING_APPLICATION_START": (True, False, "The application start is missing."),
    "MISSING_APPLICATION_END": (True, False, "The application end is missing."),
    "CONTRADICTORY_ENDPOINTS": (True, False, "An end time precedes its start time."),
    "UNRESOLVED_JOB": (True, False, "A job has no recognised outcome."),
    "UNRESOLVED_STAGE": (True, False, "A stage attempt has no completion."),
    "UNMATCHED_TASK_START": (True, False, "A task start has no matching task end."),
    "UNTIMED_SUCCESS": (True, False, "A successful task attempt has no usable index or duration."),
    "CORRUPT_ARCHIVE_DATA": (True, False, "The archive's event data is damaged after valid "
                                          "records; replay stopped there."),
    "IN_PROGRESS_INPUT": (True, False, "The input is marked as still being written."),
    "INPUT_CHANGED": (True, False, "The input changed or disappeared while it was being read."),
}
WARNING_ORDER = list(WARNINGS)


class Invalid(Exception):
    """A record that is structurally rejected."""


class Fatal(Exception):
    """A condition that ends the run with status error.

    phase is "source" (before any record), "read" (at a record, with its line)
    or "eof" (after the last line).
    """

    def __init__(self, code, phase="source", line=None):
        super().__init__(code)
        self.code = code
        self.phase = phase
        self.line = line


# ================================================================ JSON records

class Obj(dict):
    """A JSON object that remembers which keys it saw more than once."""

    def __init__(self, pairs):
        super().__init__()
        self.repeated = set()
        for key, value in pairs:
            if key in self:
                self.repeated.add(key)
            self[key] = value


class Int(int):
    """A JSON integer that remembers whether it was written with a minus sign."""

    negative = False


def _int(text):
    value = Int(int(text))
    value.negative = text.startswith("-")
    return value


def _reject_constant(name):
    raise Invalid("non-finite number")


def _check_structure(value, depth):
    """Depth (an object or array is one level) and lone surrogates, anywhere."""
    if isinstance(value, (dict, list)):
        if depth + 1 > MAX_DEPTH:
            raise Invalid("too deep")
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, item in items:
            if isinstance(key, str):
                _check_string(key)
            _check_structure(item, depth + 1)
    elif isinstance(value, str):
        _check_string(value)


def _check_string(text):
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise Invalid("lone surrogate")


def parse_record(body):
    """One line's bytes (no terminator) to a JSON object, or Invalid."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise Invalid("not UTF-8")
    try:
        value = json.loads(text, object_pairs_hook=Obj, parse_int=_int,
                           parse_float=Decimal, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise Invalid("not JSON")
    _check_structure(value, 0)
    if not isinstance(value, dict):
        raise Invalid("not an object")
    return value


MISSING = object()


def field(obj, key):
    """An approved key's value, MISSING when absent; a repeated approved key is Invalid."""
    if not isinstance(obj, Obj):
        return MISSING
    if key in obj.repeated:
        raise Invalid("repeated approved key %s" % key)
    return obj.get(key, MISSING)


def u64(obj, key, required=False):
    value = field(obj, key)
    if value is MISSING:
        if required:
            raise Invalid("missing %s" % key)
        return None
    if not isinstance(value, Int) or value.negative or value > U64_MAX:
        raise Invalid("bad counter %s" % key)
    return int(value)


def string(obj, key, required=False, max_bytes=None):
    value = field(obj, key)
    if value is MISSING:
        if required:
            raise Invalid("missing %s" % key)
        return None
    if not isinstance(value, str):
        raise Invalid("bad string %s" % key)
    if max_bytes is not None and len(value.encode("utf-8")) > max_bytes:
        raise Invalid("too long %s" % key)
    return value


def child(obj, key, required=False):
    value = field(obj, key)
    if value is MISSING:
        if required:
            raise Invalid("missing %s" % key)
        return None
    if not isinstance(value, dict):
        raise Invalid("bad object %s" % key)
    return value


def valid_version(text):
    return len(text.encode("utf-8")) <= MAX_VERSION_BYTES and VERSION_RE.fullmatch(text) is not None


def setting_value(value):
    if not isinstance(value, str):
        return None
    if len(value.encode("utf-8")) > MAX_SETTING_BYTES or SETTING_RE.fullmatch(value) is None:
        return None
    return value


# ================================================================ replay

class Stage:
    def __init__(self, stage_id, attempt_id):
        self.stage_id = stage_id
        self.attempt_id = attempt_id
        self.submitted = None
        self.completed = None
        self.failure = False
        self.completion_seen = False


class Reducer:
    def __init__(self):
        self.records = 0
        self.ignored = 0
        self.invalid = 0
        self.unknown = 0
        self.usable = 0
        self.spark_version = None
        self.version_line = None
        self.settings = None
        self.app_identity = None
        self.app_start = None
        self.app_end = None
        self.jobs = {}            # job_id -> outcome ("succeeded", "failed" or None)
        self.job_times = {}       # job_id -> {"submitted": Opt u64, "completed": Opt u64} (WT-04)
        self.stages = {}          # (stage, attempt) -> Stage
        self.lifecycle = {}       # dedup key -> projection
        self.task_starts = {}     # (stage, attempt, task) -> projection
        self.task_ends = {}       # (stage, attempt, task) -> task dict
        self.task_end_records = 0
        self.task_start_records = 0
        self.carried_attempt_id = False
        self.legacy = []          # (line, kind, payload) held until end of input
        self.occurrences = []     # (code, location or None, phase)
        self.segments_read = 1
        self.compacted = False
        self.dbc_valid = False
        self.context_id = None

    # ---------------------------------------------------------------- helpers

    def warn(self, code, line, phase="read"):
        self.occurrences.append((code, line, phase))

    def once(self, key, projection, line):
        """Exact repeats count once (spec RP-04). True when the record is new."""
        if key not in self.lifecycle:
            self.lifecycle[key] = projection
            return True
        self.warn("DUPLICATE_EVENT" if self.lifecycle[key] == projection else "CONFLICTING_EVENT", line)
        return False

    def stage(self, stage_id, attempt_id, line):
        key = (stage_id, attempt_id)
        if key not in self.stages:
            if len(self.stages) >= MAX_STAGE_ATTEMPTS:
                raise Fatal("RESOURCE_LIMIT", "read", line)
            self.stages[key] = Stage(stage_id, attempt_id)
        return self.stages[key]

    # ---------------------------------------------------------------- lines

    def feed_line(self, line, kind, body):
        """kind: "record", "oversized"; body: the line's bytes without terminator."""
        self.records += 1
        if kind == "oversized":
            self.invalid += 1
            self.warn("OVERSIZED_RECORD", line)
            return
        try:
            event = parse_record(body)
            name = string(event, "Event", required=True)
            if name == DBC_METADATA:
                self.on_DBCMetadata(event, line)
            elif name in USED_EVENTS:
                getattr(self, "on_" + name[len("SparkListener"):])(event, line)
            elif name in IGNORED_EVENTS:
                self.ignored += 1
            else:
                self.unknown += 1
        except Invalid:
            self.invalid += 1
            self.warn("TRUNCATED_RECORD" if kind == "unterminated" else "INVALID_RECORD", line)

    def used(self, name):
        if name not in METADATA_EVENTS:
            self.usable += 1

    # ---------------------------------------------------------------- metadata

    def on_LogStart(self, event, line):
        version = string(event, "Spark Version", required=True)
        self.used("SparkListenerLogStart")
        self.version_hint(version, line)

    def version_hint(self, version, line):
        """A version from a log start or (slice 002, VEN-03) a Databricks metadata record."""
        if not valid_version(version):
            self.warn("INVALID_VERSION", line)
            return
        if self.spark_version is None:
            self.spark_version = version
            self.version_line = line
        elif version != self.spark_version:
            self.warn("CONTRADICTORY_VERSION", line)

    def on_DBCMetadata(self, event, line):
        """Slice 002 VEN-01, VEN-03, VEN-06: the approved keys only; Timestamp unread."""
        metadata = dbc_metadata(event)
        self.used(DBC_METADATA)
        self.dbc_valid = True
        if self.context_id is None:
            self.context_id = metadata["context_id"]
        elif metadata["context_id"] != self.context_id:
            raise Fatal("MULTIPLE_APPLICATIONS", "read", line)
        if metadata["version"] is not None:
            self.version_hint(metadata["version"], line)

    def on_EnvironmentUpdate(self, event, line):
        props = field(event, "Spark Properties")
        values = {key: None for key in SETTING_KEYS}
        if isinstance(props, Obj):
            for key in SETTING_KEYS:
                value = field(props, key)
                values[key] = None if value is MISSING else setting_value(value)
        self.used("SparkListenerEnvironmentUpdate")
        if self.settings is None:
            self.settings = values
        elif values != self.settings:
            self.warn("CONFLICTING_EVENT", line)

    # ---------------------------------------------------------------- application

    def on_ApplicationStart(self, event, line):
        ts = u64(event, "Timestamp", required=True)
        identity = (string(event, "App ID", max_bytes=MAX_IDENTITY_BYTES),
                    string(event, "App Attempt ID", max_bytes=MAX_IDENTITY_BYTES))
        self.used("SparkListenerApplicationStart")
        if self.app_start is None:
            self.app_identity, self.app_start = identity, ts
            return
        if identity == self.app_identity and ts == self.app_start:
            self.warn("DUPLICATE_EVENT", line)
        elif identity[0] is None or self.app_identity[0] is None:
            raise Fatal("AMBIGUOUS_APPLICATION", "read", line)
        elif identity != self.app_identity:
            raise Fatal("MULTIPLE_APPLICATIONS", "read", line)
        else:
            self.warn("CONFLICTING_EVENT", line)

    def on_ApplicationEnd(self, event, line):
        ts = u64(event, "Timestamp", required=True)
        self.used("SparkListenerApplicationEnd")
        if self.once(("app_end",), ts, line):
            self.app_end = ts

    # ---------------------------------------------------------------- jobs

    def job(self, job_id, line):
        if job_id not in self.jobs:
            if len(self.jobs) >= MAX_JOBS:
                raise Fatal("RESOURCE_LIMIT", "read", line)
            self.jobs[job_id] = None
        return job_id

    def on_JobStart(self, event, line):
        job_id = u64(event, "Job ID", required=True)
        submitted = u64(event, "Submission Time")
        stage_ids = field(event, "Stage IDs")
        if not isinstance(stage_ids, list):
            raise Invalid("Stage IDs")
        for value in stage_ids:
            if not isinstance(value, Int) or value.negative or value > U64_MAX:
                raise Invalid("Stage IDs element")
        self.used("SparkListenerJobStart")
        if self.once(("job_start", job_id), submitted, line):
            self.job(job_id, line)
            self.job_times.setdefault(job_id, {"submitted": None, "completed": None})["submitted"] = submitted

    def on_JobEnd(self, event, line):
        job_id = u64(event, "Job ID", required=True)
        completed = u64(event, "Completion Time")
        result = string(child(event, "Job Result", required=True), "Result", required=True)
        outcome = {"JobSucceeded": "succeeded", "JobFailed": "failed"}.get(result)
        self.used("SparkListenerJobEnd")
        if not self.once(("job_end", job_id), (completed, outcome or "unclassified"), line):
            return
        self.job(job_id, line)
        self.jobs[job_id] = outcome
        self.job_times.setdefault(job_id, {"submitted": None, "completed": None})["completed"] = completed
        if outcome is None:
            self.warn("UNCLASSIFIED_JOB_RESULT", line)

    # ---------------------------------------------------------------- stages and tasks

    def attempt_id(self, obj):
        """(attempt, legacy): a record without Stage Attempt ID is held provisionally."""
        attempt = u64(obj, "Stage Attempt ID")
        return (0, True) if attempt is None else (attempt, False)

    def stage_record(self, event, completed):
        info = child(event, "Stage Info", required=True)
        stage_id = u64(info, "Stage ID", required=True)
        attempt, legacy = self.attempt_id(info)
        submitted = u64(info, "Submission Time")
        payload = {"stage_id": stage_id, "attempt": attempt, "submitted": submitted}
        if completed:
            payload["completed"] = u64(info, "Completion Time")
            failure = field(info, "Failure Reason")
            if failure is not MISSING and not isinstance(failure, str):
                raise Invalid("Failure Reason")
            payload["failure"] = failure is not MISSING
        return payload, legacy

    def on_StageSubmitted(self, event, line):
        payload, legacy = self.stage_record(event, completed=False)
        self.route(line, "stage_submitted", payload, legacy)

    def on_StageCompleted(self, event, line):
        payload, legacy = self.stage_record(event, completed=True)
        self.route(line, "stage_completed", payload, legacy)

    def task_record(self, event):
        stage_id = u64(event, "Stage ID", required=True)
        attempt, legacy = self.attempt_id(event)
        info = child(event, "Task Info", required=True)
        payload = {
            "stage_id": stage_id, "attempt_id": attempt,
            "task_id": u64(info, "Task ID", required=True),
            "index": u64(info, "Index"),
            "attempt": u64(info, "Attempt"),
            "launch": u64(info, "Launch Time"),
        }
        return payload, legacy, info

    def on_TaskStart(self, event, line):
        payload, legacy, _ = self.task_record(event)
        self.route(line, "task_start", payload, legacy)

    def on_TaskEnd(self, event, line):
        payload, legacy, info = self.task_record(event)
        payload["finish"] = u64(info, "Finish Time")
        # Slice 003 data-model.md Approved keys (addition): task ends only; a
        # task start's Getting Result Time stays unread.
        payload["getting_result"] = u64(info, "Getting Result Time")
        speculative = field(info, "Speculative")
        if speculative is not MISSING and not isinstance(speculative, bool):
            raise Invalid("Speculative")
        payload["speculative"] = None if speculative is MISSING else speculative
        payload["reason"] = string(child(event, "Task End Reason", required=True), "Reason", required=True)
        metrics = field(event, "Task Metrics")
        if metrics is MISSING or metrics is None:
            payload["metrics"] = None
        elif isinstance(metrics, dict):
            payload["metrics"] = project_metrics(metrics)
        else:
            raise Invalid("Task Metrics")
        self.route(line, "task_end", payload, legacy)

    def route(self, line, kind, payload, legacy):
        """Apply a stage or task record now, or hold it until end of input (IN-07)."""
        self.usable += 1
        if kind == "task_end":
            self.count_store("end", line)
        elif kind == "task_start":
            self.count_store("start", line)
        if legacy:
            self.legacy.append((line, kind, payload))
        else:
            self.carried_attempt_id = True
            self.apply(line, kind, payload)

    def count_store(self, kind, line):
        if kind == "end":
            if self.task_end_records >= MAX_TASK_ENDS:
                raise Fatal("RESOURCE_LIMIT", "read", line)
            self.task_end_records += 1
        else:
            if self.task_start_records >= MAX_TASK_STARTS:
                raise Fatal("RESOURCE_LIMIT", "read", line)
            self.task_start_records += 1

    def apply(self, line, kind, p):
        if kind == "stage_submitted":
            if self.once(("stage_submitted", p["stage_id"], p["attempt"]), p["submitted"], line):
                row = self.stage(p["stage_id"], p["attempt"], line)
                if row.submitted is None:
                    row.submitted = p["submitted"]
        elif kind == "stage_completed":
            projection = (p["submitted"], p["completed"], p["failure"])
            if self.once(("stage_completed", p["stage_id"], p["attempt"]), projection, line):
                row = self.stage(p["stage_id"], p["attempt"], line)
                if row.submitted is None:
                    row.submitted = p["submitted"]
                row.completed = p["completed"]
                row.failure = p["failure"]
                row.completion_seen = True
        elif kind == "task_start":
            key = (p["stage_id"], p["attempt_id"], p["task_id"])
            projection = (p["index"], p["attempt"], p["launch"])
            if key in self.task_starts:
                same = self.task_starts[key] == projection
                self.warn("DUPLICATE_EVENT" if same else "CONFLICTING_EVENT", line)
                return
            self.task_starts[key] = projection
            self.stage(p["stage_id"], p["attempt_id"], line)
        elif kind == "task_end":
            key = (p["stage_id"], p["attempt_id"], p["task_id"])
            reason = p["reason"]
            known = reason in SUCCESS_REASONS | KILLED_REASONS | FAILED_REASONS | OTHER_REASONS
            projection = dict(p, reason=reason if known else "<unknown>")  # OQ-21
            if key in self.task_ends:
                same = self.task_ends[key]["projection"] == projection
                self.warn("DUPLICATE_EVENT" if same else "CONFLICTING_EVENT", line)
                return
            task = dict(p, projection=projection)
            if reason in SUCCESS_REASONS:
                task["outcome"] = "success"
            elif reason in KILLED_REASONS:
                task["outcome"] = "killed"
            elif reason in FAILED_REASONS:
                task["outcome"] = "failed"
            else:
                task["outcome"] = "other"
                if not known:
                    self.warn("UNKNOWN_TASK_END_REASON", line)
            self.task_ends[key] = task
            self.stage(p["stage_id"], p["attempt_id"], line)

    # ---------------------------------------------------------------- end of input

    def resolve_legacy(self):
        """IN-07: accept every held record as attempt 0, or quarantine them all."""
        if not self.legacy:
            return
        if not self.carried_attempt_id:
            for line, kind, payload in self.legacy:
                self.apply(line, kind, payload)
            first = self.legacy[0][0]
            for _ in self.legacy:
                self.warn("LEGACY_ATTEMPT_ID", first)
        else:
            for line, _, _ in self.legacy:
                self.usable -= 1
                self.invalid += 1
                self.warn("INVALID_RECORD", line, "quarantine")
        self.legacy = []


def extra_counters(metrics):
    """The 27 further counters (slice 003 data-model.md Counters), validated under
    the approved-key rules (research R12 difference 25, spec CNT-01) and, since
    slice 003, kept in Counters order (spec CNT-02; R26). A non-object parent
    holds no counters (OQ-22)."""
    def sub(obj, name):
        value = field(obj, name)
        return value if isinstance(value, dict) else None

    read = sub(metrics, "Shuffle Read Metrics")
    parents = {
        "top": metrics,
        "read": read,
        "push": sub(read, "Push Based Shuffle") if read is not None else None,
        "write": sub(metrics, "Shuffle Write Metrics"),
        "input": sub(metrics, "Input Metrics"),
        "output": sub(metrics, "Output Metrics"),
    }
    # Validate in 001a's order (parent by parent), then project in Counters order.
    for parent, keys in (
        ("top", EXTRA_COUNTERS_TOP), ("read", EXTRA_COUNTERS_SHUFFLE_READ),
        ("push", EXTRA_COUNTERS_PUSH), ("write", EXTRA_COUNTERS_SHUFFLE_WRITE),
        ("input", EXTRA_COUNTERS_INPUT), ("output", EXTRA_COUNTERS_OUTPUT),
    ):
        if parents[parent] is not None:
            for key in keys:
                u64(parents[parent], key)
    return tuple(u64(parents[parent], name) if parents[parent] is not None else None
                 for _, parent, name, _ in COUNTERS)


def project_metrics(metrics):
    """Map one Task Metrics object to the section 11 dictionary (None: counter absent),
    with the separate read counters and the 27 further counters (slice 003)."""
    def sub(name):
        value = field(metrics, name)
        return value if isinstance(value, dict) else None  # OQ-22

    counters = extra_counters(metrics)
    read = sub("Shuffle Read Metrics")
    local = u64(read, "Local Bytes Read") if read is not None else None
    remote = u64(read, "Remote Bytes Read") if read is not None else None
    write = sub("Shuffle Write Metrics")
    inputs = sub("Input Metrics")
    return {
        "executor_run_ms": u64(metrics, "Executor Run Time"),
        "jvm_gc_ms": u64(metrics, "JVM GC Time"),
        "input_bytes": u64(inputs, "Bytes Read") if inputs is not None else None,
        "shuffle_read_bytes": None if local is None or remote is None else local + remote,
        "shuffle_write_bytes": u64(write, "Shuffle Bytes Written") if write is not None else None,
        "disk_spill_bytes": u64(metrics, "Disk Bytes Spilled"),
        "memory_spill_bytes": u64(metrics, "Memory Bytes Spilled"),
        "max_task_peak_execution_bytes": u64(metrics, "Peak Execution Memory"),
        # Projected separately (001a TaskRecord.metric_values), so a repeat that
        # moves bytes between them is a conflict, not a duplicate.
        "local_bytes_read": local,
        "remote_bytes_read": remote,
        "counters": counters,
    }


def counter(task, key):
    """One further counter of a measured attempt, or None."""
    return task["metrics"]["counters"][COUNTER_KEYS.index(key)]


# ================================================================ aggregation

def family(r):
    """Slice 002 VEN-02: databricks_classic on a valid metadata record (finish
    has already required a usable standard event), emr on an -amzn- tag."""
    if r.dbc_valid:
        return "databricks_classic"
    if r.spark_version is not None and AMZN_RE.search(r.spark_version):
        return "emr"
    return "spark"


def dbc_metadata(event):
    """DBCEventLoggingListenerMetadata's approved keys, or Invalid (002 data-model.md)."""
    version = string(event, "Spark Version")
    rollover = u64(event, "Rollover Number", required=True)
    ctx = field(event, "SparkContext Id")
    if ctx is MISSING or not isinstance(ctx, Int) or (ctx.negative and ctx == 0) or not I64_MIN <= ctx <= I64_MAX:
        raise Invalid("bad SparkContext Id")
    return {"version": version, "rollover": rollover, "context_id": int(ctx)}


def checked(value):
    if value > U128_MAX:
        raise Fatal("ARITHMETIC_OVERFLOW", "eof")
    return value


def task_counts(tasks):
    counts = {"success": 0, "failed": 0, "killed": 0, "other": 0, "speculative": 0}
    for task in tasks:
        counts[task["outcome"]] += 1
        if task["speculative"] is True:
            counts["speculative"] += 1
    return counts


def aggregate(tasks):
    """(metrics, samples, unmeasured) over the measured attempts in scope (FR-01.4)."""
    measured = [t for t in tasks if t["metrics"] is not None]
    totals, samples = {}, {}
    for key in METRIC_KEYS:
        values = [t["metrics"][key] for t in measured if t["metrics"][key] is not None]
        samples[key] = len(values)
        if not values or len(values) != len(measured):
            totals[key] = None
        elif key == "max_task_peak_execution_bytes":
            totals[key] = max(values)
        else:
            totals[key] = checked(sum(values))
    return totals, samples, len(tasks) - len(measured)


def duration(task):
    launch, finish = task["launch"], task["finish"]
    if launch is None or finish is None or finish == 0 or finish < launch:
        return None
    return finish - launch


def winners(tasks):
    """One successful timed attempt per index (FR-05.1); usable False on an untimed success."""
    best, usable = {}, True
    for task in tasks:
        if task["outcome"] != "success":
            continue
        if task["index"] is None or duration(task) is None:
            usable = False
            continue
        current = best.get(task["index"])
        if current is None or (task["finish"], task["task_id"]) < (current["finish"], current["task_id"]):
            best[task["index"]] = task
    return list(best.values()), usable


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return None
    if n % 2 == 1:
        return Fraction(ordered[n // 2])
    return Fraction(ordered[n // 2 - 1] + ordered[n // 2], 2)


def two_places(fraction):
    """Round half away from zero to two places (section 6), exactly."""
    magnitude = abs(Fraction(fraction)) * 100
    whole, remainder = divmod(magnitude.numerator, magnitude.denominator)
    if remainder * 2 >= magnitude.denominator:
        whole += 1
    text = "%d.%02d" % (whole // 100, whole % 100)
    return "-" + text if fraction < 0 and whole != 0 else text


def ms_text(fraction):
    """Exact millisecond string; a half becomes ".5" (OQ-1, closed)."""
    if fraction is None:
        return None
    if fraction.denominator == 1:
        return str(fraction.numerator)
    if fraction.denominator == 2:
        return "%d.5" % (fraction.numerator // 2)
    raise AssertionError("median is always a whole or half millisecond")


def text_or_null(value):
    return None if value is None else str(value)


# ---------------------------------------------------------------- slice 003 figures

def p95(values):
    """Nearest-rank p95 (slice 003 data-model.md Order statistics): v[(95n + 99) // 100]."""
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[(95 * len(ordered) + 99) // 100 - 1]


def clip(interval, low, high):
    """An interval clipped to [low, high], or None when nothing of it is left."""
    start, end = max(interval[0], low), min(interval[1], high)
    return (start, end) if end > start else None


def union_length(intervals):
    """Total length of the union, by sorting starts and merging overlaps."""
    total, current = 0, None
    for start, end in sorted(intervals):
        if current is None or start > current[1]:
            if current is not None:
                total += current[1] - current[0]
            current = [start, end]
        else:
            current[1] = max(current[1], end)
    if current is not None:
        total += current[1] - current[0]
    return total


def wall_time(r, runtime, all_tasks):
    """Slice 003 data-model.md WallTime (spec WT-01 to WT-04)."""
    stages, untimed_stages = [], 0
    for key in sorted(r.stages):
        row = r.stages[key]
        if row.submitted is not None and row.completed is not None and row.completed >= row.submitted:
            stages.append((row.submitted, row.completed))
        else:
            untimed_stages += 1
    tasks, untimed_tasks = [], 0
    for task in all_tasks:
        if duration(task) is None:
            untimed_tasks += 1
        else:
            tasks.append((task["launch"], task["finish"]))
    jobs, untimed_jobs = [], 0
    for job_id in sorted(r.jobs):
        times = r.job_times.get(job_id, {"submitted": None, "completed": None})
        s, c = times["submitted"], times["completed"]
        if s is None or c is None or c < s:
            untimed_jobs += 1
        else:
            jobs.append((s, c))
    out = {k: None for k in WALL_KEYS}
    if runtime is not None:
        low, high = r.app_start, r.app_end

        def clipped(intervals):
            return [x for x in (clip(i, low, high) for i in intervals) if x is not None]

        covered = union_length(clipped(stages))
        busy = union_length(clipped(tasks))
        jobs_or_tasks = union_length(clipped(jobs) + clipped(tasks))
        out = {
            "stage_covered_ms": str(covered),
            "outside_stages_ms": str(runtime - covered),
            "busy_ms": str(busy),
            "idle_ms": str(runtime - busy),
            "job_without_task_ms": str(jobs_or_tasks - busy),
            "no_job_ms": str(runtime - jobs_or_tasks),
        }
    out["untimed_stage_attempts"] = untimed_stages
    out["untimed_task_attempts"] = untimed_tasks
    out["untimed_jobs"] = untimed_jobs
    return out


def complete_total(measured, get):
    """Section 11's rule for a sum: every measured attempt carries it and at least one does."""
    values = [get(t) for t in measured]
    if not values or any(v is None for v in values):
        return None
    return checked(sum(values))


def scheduler_delay(task):
    """Spark's scheduler delay of one measured attempt (spec TT-03), or None when an input is missing."""
    m = task["metrics"]
    run = m["executor_run_ms"]
    deser = counter(task, "executor_deserialize_ms")
    ser = counter(task, "result_serialization_ms")
    fetch_start = task["getting_result"]
    span = duration(task)
    if span is None or run is None or deser is None or ser is None or fetch_start is None:
        return None
    if span == 0:
        return 0
    getting = task["finish"] - fetch_start if fetch_start > 0 else 0  # signed: may be negative
    return max(0, span - run - deser - ser - getting)


def task_time(tasks, totals):
    """Slice 003 data-model.md TaskTime over the measured attempts in scope (spec TT-01 to TT-03)."""
    measured = [t for t in tasks if t["metrics"] is not None]
    run = totals["executor_run_ms"]

    def ratio(numerator, scale):
        if numerator is None or run is None or run == 0:
            return None
        return two_places(Fraction(numerator, scale * run))

    fetch = complete_total(measured, lambda t: counter(t, "shuffle_fetch_wait_ms"))
    write = complete_total(measured, lambda t: counter(t, "shuffle_write_time_ns"))
    cpu = complete_total(measured, lambda t: counter(t, "executor_cpu_ns"))
    delay = complete_total(measured, scheduler_delay)
    return {
        "gc_ratio": ratio(totals["jvm_gc_ms"], 1),
        "fetch_wait_ratio": ratio(fetch, 1),
        "shuffle_write_ratio": ratio(write, 10 ** 6),
        "cpu_ratio": ratio(cpu, 10 ** 6),
        "scheduler_delay_ms": text_or_null(delay),
    }


def counter_aggregates(tasks):
    """(counters, counter_samples) at application scope (spec CNT-02; brief section 11 null rule)."""
    measured = [t for t in tasks if t["metrics"] is not None]
    values, samples = {}, {}
    for i, (key, _, _, aggregate_kind) in enumerate(COUNTERS):
        present = [t["metrics"]["counters"][i] for t in measured if t["metrics"]["counters"][i] is not None]
        samples[key] = len(present)
        if not present or len(present) != len(measured):
            values[key] = None
        elif aggregate_kind == "max":
            values[key] = str(max(present))
        else:
            values[key] = str(checked(sum(present)))
    return values, samples


def attempt_cost(attempts):
    """Slice 003 data-model.md AttemptCost: (count, duration_total, run_total)."""
    durations = [duration(t) for t in attempts]
    duration_total = None
    if attempts and all(d is not None for d in durations):
        duration_total = checked(sum(durations))
    measured = [t for t in attempts if t["metrics"] is not None]
    run_total = complete_total(measured, lambda t: t["metrics"]["executor_run_ms"])
    return len(attempts), duration_total, run_total


def read_bytes(task):
    """Input plus local and remote shuffle bytes read by a winner, or None (FND-01)."""
    m = task["metrics"]
    if m is None or m["input_bytes"] is None or m["shuffle_read_bytes"] is None:
        return None
    return m["input_bytes"] + m["shuffle_read_bytes"]


def half_text(fraction):
    """A half string (an exact median of bytes), as ms_text."""
    return ms_text(fraction)


def stage_row(reducer, row, tasks):
    metrics, samples, unmeasured = aggregate(tasks)
    won, usable = winners(tasks)
    durations = [duration(t) for t in won]
    med = median(durations)
    top = sorted(won, key=lambda t: (-duration(t), t["task_id"]))[:MAX_SLOW_TASKS]
    stage_duration = None
    if row.submitted is not None and row.completed is not None:
        if row.completed >= row.submitted:
            stage_duration = row.completed - row.submitted
        else:
            reducer.warn("CONTRADICTORY_ENDPOINTS", None, "eof")
    if row.completion_seen:
        outcome = "failed" if row.failure else "succeeded"
    else:
        outcome = "unresolved"
        reducer.warn("UNRESOLVED_STAGE", None, "eof")
    if not usable:
        reducer.warn("UNTIMED_SUCCESS", None, "eof")
    counts = task_counts(tasks)
    report = {
        "stage_id": str(row.stage_id),
        "attempt_id": str(row.attempt_id),
        "outcome": outcome,
        "duration_ms": text_or_null(stage_duration),
        "tasks": counts,
        "metrics": {k: text_or_null(v) for k, v in metrics.items()},
        "samples": samples,
        "unmeasured_attempts": unmeasured,
        "duration_samples": len(durations),
        "median_ms": ms_text(med),
        "max_ms": text_or_null(max(durations) if durations else None),
        "slowest_tasks": [
            {
                "task_id": str(t["task_id"]),
                "index": text_or_null(t["index"]),
                "attempt": text_or_null(t["attempt"]),
                "duration_ms": str(duration(t)),
                "speculative": t["speculative"],
            }
            for t in top
        ],
        "task_time": task_time(tasks, metrics),
    }

    def finding(code, evidence):
        return {"code": code, "stage_id": str(row.stage_id),
                "attempt_id": str(row.attempt_id), "evidence": evidence}

    measured = [t for t in tasks if t["metrics"] is not None]
    findings = []
    if usable and len(durations) >= 8 and med > 0:
        biggest = max(durations)
        if biggest >= 3 * med and biggest - med >= 1000:
            reads = [read_bytes(w) for w in won]
            slowest_read = median_read = read_ratio = None
            if all(v is not None for v in reads):  # StageAgg.read_readers == winners
                slowest_read = read_bytes(top[0])
                median_read = median(reads)
                if median_read != 0:
                    read_ratio = two_places(Fraction(slowest_read) / median_read)
            findings.append(finding("LONG_TASK_TAIL", {
                "duration_samples": len(durations),
                "median_ms": ms_text(med),
                "max_ms": str(biggest),
                "ratio": two_places(Fraction(biggest) / med),
                "slowest_task_id": str(top[0]["task_id"]),
                "drag_ms": ms_text(Fraction(biggest) - med),
                "p95_ms": str(p95(durations)),
                "slowest_read_bytes": text_or_null(slowest_read),
                "median_read_bytes": half_text(median_read),
                "read_ratio": read_ratio,
            }))
    if metrics["disk_spill_bytes"] is not None and metrics["disk_spill_bytes"] > 0:
        disk = [t["metrics"]["disk_spill_bytes"] for t in measured]
        memory = None
        if metrics["memory_spill_bytes"] is not None:
            memory = [t["metrics"]["memory_spill_bytes"] for t in measured]
        findings.append(finding("DISK_SPILL", {
            "disk_spill_bytes": str(metrics["disk_spill_bytes"]),
            "measured_attempts": samples["disk_spill_bytes"],
            "memory_spill_bytes": text_or_null(metrics["memory_spill_bytes"]),
            "max_task_disk_spill_bytes": str(max(disk)),
            "median_task_disk_spill_bytes": half_text(median(disk)),
            "max_task_memory_spill_bytes": None if memory is None else str(max(memory)),
            "median_task_memory_spill_bytes": None if memory is None else half_text(median(memory)),
        }))
    if counts["failed"] > 0:
        killed_count, killed_duration, killed_run = attempt_cost(
            [t for t in tasks if t["outcome"] == "killed"])
        _, failed_duration, failed_run = attempt_cost([t for t in tasks if t["outcome"] == "failed"])
        findings.append(finding("FAILED_ATTEMPTS", {
            "failed_count": counts["failed"], "total_attempts": len(tasks),
            "killed_count": killed_count,
            "failed_duration_ms": text_or_null(failed_duration),
            "failed_executor_run_ms": text_or_null(failed_run),
            "killed_duration_ms": text_or_null(killed_duration),
            "killed_executor_run_ms": text_or_null(killed_run),
        }))
    shuffle = [w["metrics"]["shuffle_read_bytes"] if w["metrics"] is not None else None for w in won]
    if (usable and len(won) >= SHUFFLE_TAIL_MIN_READERS
            and all(v is not None for v in shuffle)):  # StageAgg.shuffle_readers == winners
        largest = max(shuffle)
        med_read = median(shuffle)
        if 2 * largest > SHUFFLE_TAIL_FACTOR * (2 * med_read) and largest > SHUFFLE_TAIL_THRESHOLD_BYTES:
            findings.append(finding("SHUFFLE_READ_TAIL", {
                "readers": len(won),
                "median_shuffle_read_bytes": half_text(med_read),
                "max_shuffle_read_bytes": str(largest),
                "ratio": None if med_read == 0 else two_places(Fraction(largest) / med_read),
                "largest_task_id": str(min(w["task_id"] for w, v in zip(won, shuffle) if v == largest)),
            }))
    return report, stage_duration, findings


def finish(r, top_n):
    """Everything decided at end of input; returns the full result and all findings."""
    r.resolve_legacy()
    if r.usable == 0:
        raise Fatal("NO_USABLE_EVENTS", "eof")

    if r.spark_version is not None and r.spark_version not in TESTED_SPARK_VERSIONS:
        r.warn("UNTESTED_VERSION", r.version_line)

    runtime = None
    if r.app_start is None:
        r.warn("MISSING_APPLICATION_START", None, "eof")
    if r.app_end is None:
        r.warn("MISSING_APPLICATION_END", None, "eof")
    if r.app_start is not None and r.app_end is not None:
        if r.app_end >= r.app_start:
            runtime = r.app_end - r.app_start
        else:
            r.warn("CONTRADICTORY_ENDPOINTS", None, "eof")

    jobs = {"succeeded": 0, "failed": 0, "unresolved": 0}
    for job_id in sorted(r.jobs):
        outcome = r.jobs[job_id]
        jobs[outcome or "unresolved"] += 1
        if outcome is None:
            r.warn("UNRESOLVED_JOB", None, "eof")

    for key in sorted(r.task_starts):
        if key not in r.task_ends:
            r.warn("UNMATCHED_TASK_START", None, "eof")

    all_tasks = list(r.task_ends.values())
    metrics, samples, unmeasured = aggregate(all_tasks)

    rows, findings = [], []
    for key in sorted(r.stages):
        tasks = [t for k, t in r.task_ends.items() if (k[0], k[1]) == key]
        report, stage_duration, stage_findings = stage_row(r, r.stages[key], tasks)
        rows.append((stage_duration, key[0], key[1], report))
        findings.extend(stage_findings)

    timed = sorted((x for x in rows if x[0] is not None), key=lambda x: (-x[0], x[1], x[2]))
    untimed = sorted((x for x in rows if x[0] is None), key=lambda x: (x[1], x[2]))
    ranked = [x[3] for x in timed + untimed]
    findings.sort(key=lambda f: (int(f["stage_id"]), int(f["attempt_id"]), f["code"]))
    counters, counter_samples = counter_aggregates(all_tasks)

    result = {
        "source": {"family": family(r), "spark_version": r.spark_version,
                   "segments": r.segments_read, "compacted": r.compacted},
        "settings": dict(r.settings) if r.settings is not None else {k: None for k in SETTING_KEYS},
        "coverage": {"records": r.records, "ignored": r.ignored,
                     "invalid": r.invalid, "unknown": r.unknown},
        "runtime_ms": text_or_null(runtime),
        "jobs": jobs,
        "tasks": task_counts(all_tasks),
        "metrics": {k: text_or_null(v) for k, v in metrics.items()},
        "samples": samples,
        "unmeasured_attempts": unmeasured,
        "stage_count": len(ranked),
        "stages_omitted": max(0, len(ranked) - top_n),
        "stages": ranked[:top_n],
        "findings_omitted": max(0, len(findings) - MAX_FINDINGS),
        "findings": findings[:MAX_FINDINGS],
        "wall_time": wall_time(r, runtime, all_tasks),
        "task_time": task_time(all_tasks, metrics),
        "counters": counters,
        "counter_samples": counter_samples,
    }
    result["efficiency"] = efficiency(result)
    return result, ranked, findings


# ================================================================ slice 011: work per unit of input

def efficiency_fractions(result):
    """{key: (Fraction or None, reason or None)} from a result's own fields
    (slice 011 data-model.md EfficiencyEntry: denominator reasons first, then
    the numerator's). `measured` is every terminal attempt less the unmeasured."""
    measured = sum(result["tasks"][k] for k in ("success", "failed", "killed", "other")) - result["unmeasured_attempts"]
    input_samples = result["samples"]["input_bytes"]
    out = {}
    for key, source, scale in EFFICIENCY:
        if input_samples == 0:
            out[key] = (None, "MISSING_INPUT")
            continue
        if input_samples < measured:
            out[key] = (None, "INCOMPLETE_INPUT")
            continue
        denominator = int(result["metrics"]["input_bytes"])
        if denominator == 0:
            out[key] = (None, "ZERO_INPUT")
            continue
        if source == ("runtime_ms",):
            numerator, samples = result["runtime_ms"], None
        else:
            numerator = result[source[0]][source[1]]
            samples = result["samples" if source[0] == "metrics" else "counter_samples"][source[1]]
        if numerator is None:
            out[key] = (None, "INCOMPLETE_METRIC" if samples is not None and 0 < samples < measured
                        else "MISSING_METRIC")
            continue
        out[key] = (Fraction(int(numerator) * scale, denominator), None)
    return out


def efficiency(result):
    return {key: {"value": None if f is None else two_places(f), "reason": reason}
            for key, (f, reason) in efficiency_fractions(result).items()}


def efficiency_deltas(a, b, partial):
    """Slice 011 data-model.md EfficiencyDelta, from exact fractions."""
    before_all, after_all = efficiency_fractions(a), efficiency_fractions(b)
    out = {}
    for key, _, _ in EFFICIENCY:
        before, after = before_all[key][0], after_all[key][0]
        d = {"before": None if before is None else two_places(before),
             "after": None if after is None else two_places(after),
             "absolute": None, "percent": None, "reason": None}
        if partial:
            d["reason"] = "PARTIAL_INPUT"
        elif before is None or after is None:
            d["reason"] = "MISSING_METRIC"
        else:
            d["absolute"] = two_places(after - before)
            if before == 0:
                d["reason"] = "ZERO_BASELINE"
            else:
                d["percent"] = two_places(100 * (after - before) / before)
        out[key] = d
    return out


# ================================================================ warnings and strict

def warning_groups(occurrences, side="input"):
    """Locations are (segment, line) for a record, (segment, line + 0.5) for a
    codec boundary after that line, and (segment, 0) for an inventory fact;
    the last two show a null line (slice 002 spec SRC-02)."""
    groups, first = {}, {}
    for code, loc, _ in occurrences:
        g = groups.setdefault(code, {"code": code, "side": side, "segment": None,
                                     "line": None, "count": 0})
        g["count"] += 1
        if loc is not None and (code not in first or loc < first[code]):
            first[code] = loc
            g["segment"] = loc[0]
            g["line"] = loc[1] if isinstance(loc[1], int) and loc[1] > 0 else None
    return [groups[c] for c in sorted(groups)]


def first_strict_defect(occurrences, fatal):
    """The defect --strict reports, or None (registry.md; OQ-15).

    Order: a source-phase fatal; then partial-marking defects located while
    reading, by line, and a reading fatal at its line; then an end-of-input
    fatal; then quarantined records by line; then unlocated defects in
    registry row order.
    """
    partial = [o for o in occurrences if WARNINGS[o[0]][0]]
    if fatal is not None and fatal.phase == "source":
        return fatal.code
    # Slice 002: inventory facts precede every line, COMPACTED_SOURCE, then
    # MISSING_SEGMENT, then ISOLATED_SEGMENT (registry row order).
    inventory = sorted((o for o in partial if o[2] == "inventory"),
                       key=lambda o: (WARNING_ORDER.index(o[0]), o[1]))
    if inventory:
        return inventory[0][0]
    read = sorted((o for o in partial if o[2] == "read"),
                  key=lambda o: (o[1], WARNING_ORDER.index(o[0])))
    if fatal is not None and fatal.phase == "read":
        earlier = [o for o in read if o[1] < fatal.line]
        return earlier[0][0] if earlier else fatal.code
    if read:
        return read[0][0]
    if fatal is not None:
        return fatal.code
    quarantine = sorted((o for o in partial if o[2] == "quarantine"), key=lambda o: o[1])
    if quarantine:
        return quarantine[0][0]
    eof = sorted((o for o in partial if o[2] == "eof"), key=lambda o: WARNING_ORDER.index(o[0]))
    return eof[0][0] if eof else None


# ================================================================ input

class Segment:
    """One file read (slice 002 data-model.md Segment): its final name, stored
    bytes and, for a ZIP member, whether the verification pass found
    structural Deflate damage that limits its replay."""

    def __init__(self, name, raw, damaged=False):
        self.name = name
        self.raw = raw
        self.damaged = damaged
        self.codec = None


class Source:
    """What select found (slice 002 data-model.md InventoryReport)."""

    def __init__(self, form, segments, facts=None, in_progress=False, isolated=False):
        self.form = form                  # "file" or "spark"
        self.segments = segments          # read order
        self.facts = facts or {}
        self.in_progress = in_progress
        self.isolated = isolated
        self.rollover_gap = False


def event_index(name):
    """Spark's index of an `events_` name, as a number up to 2^63 - 1, or None."""
    text = name[len("events_"):].split("_", 1)[0]
    if not text or any(c < "0" or c > "9" for c in text):
        return None
    value = int(text)
    return value if value <= MAX_INDEX else None


def suffix_codec(name):
    """Spark's codecName: the last dot part after removing `.compact` and
    `.inprogress`, as a codec, or None when it names no codec."""
    base = name[:-len(".compact")] if name.endswith(".compact") else name
    base = base[:-len(".inprogress")] if base.endswith(".inprogress") else base
    if "." not in base:
        return None
    return SUFFIX_CODECS.get(base.rsplit(".", 1)[1])


def classify(entries):
    """Spark v2 roles for (name, kind) entries, kind "file" or "dir" (INV-02, INV-03).

    Returns None when no visible regular file has a Spark name; otherwise the
    facts and the event files, for ordering."""
    facts = {"unrelated": 0, "subdirs": 0, "events": 0, "status": 0, "in_progress": False}
    events = []
    spark = False
    for name, kind in entries:
        if name.startswith("."):
            continue
        if kind == "dir":
            facts["subdirs"] += 1
        elif name.startswith("events_"):
            index = event_index(name)
            if index is None:
                raise Fatal("UNSUPPORTED_LAYOUT")
            events.append((index, name.endswith(".compact"), name))
            spark = True
        elif name.startswith("appstatus_"):
            facts["status"] += 1
            facts["in_progress"] = facts["in_progress"] or name.endswith(".inprogress")
            spark = True
        else:
            facts["unrelated"] += 1
    if not spark:
        return None, None
    if len(events) > MAX_SEGMENTS:
        raise Fatal("RESOURCE_LIMIT")
    facts["events"] = len(events)
    return facts, events


def order(facts, events):
    """INV-04 and INV-05: the names read, in order, with duplicates, gaps and compaction."""
    events = sorted(events, key=lambda e: (e[0], e[1], e[2].encode("utf-8")))
    keys = [(i, c) for i, c, _ in events]
    last_compact = max((k for k, (_, c, _) in enumerate(events) if c), default=None)
    start = last_compact if last_compact is not None else 0
    read = events[start:]
    duplicate = None
    for k in range(1, len(events)):
        if keys[k] == keys[k - 1]:
            in_read = k - 1 >= start
            duplicate = "in_read" if in_read or duplicate == "in_read" else "before_read"
    gaps = []
    previous = None
    for ordinal, (index, compacted, _) in enumerate(read, start=1):
        if previous is None:
            if not compacted and index != 1:
                gaps.append((ordinal, True))
        elif index != previous and index != previous + 1:
            gaps.append((ordinal, False))
        previous = index
    facts.update({"duplicate": duplicate, "gaps": gaps, "compacted": last_compact is not None})
    return [name for _, _, name in read]


def first_record(name, raw):
    """Slice 002 RL-06 and VEN-04: what a file's first line says about its
    place in a Databricks rollover set: ("part", metadata), ("ambiguous",
    None) for an event record (one JSON object with an `Event` string)
    without valid metadata, or an empty, blank or oversized first line, or
    ("other", None) for anything else, a line that is not one JSON object
    included (spec implementation clarifications, 31 December 2026). The
    codec is chosen as for replay, so codec refusals apply."""
    codec = choose_codec(name, raw, False)
    data = raw
    if codec != "plain":
        data, fault = streams.decode(codec, raw, MAX_DECODED_BYTES)
        if fault == "limit":
            raise Fatal("RESOURCE_LIMIT")
        if fault == "unsupported":
            raise Fatal("UNSUPPORTED_CODEC")
        if data.startswith(tuple(ZIP_SIGNATURES)):
            raise Fatal("NESTED_ARCHIVE")
        if streams.signature_codec(data) is not None:
            raise Fatal("UNSUPPORTED_CODEC")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    end = data.find(b"\n")
    line = data if end < 0 else data[:end]
    if line.endswith(b"\r"):
        line = line[:-1]
    if not line.strip(b" \t\r") or len(line) > MAX_LINE_BYTES:
        return "ambiguous", None
    try:
        event = parse_record(line)
    except Invalid:
        return "other", None
    try:
        name_value = string(event, "Event")
    except Invalid:
        name_value = None
    if name_value is None:
        return "other", None
    if name_value != DBC_METADATA:
        return "ambiguous", None
    try:
        return "part", dbc_metadata(event)
    except Invalid:
        return "ambiguous", None


def rollover(files):
    """VEN-04: a Databricks rollover set from (name, kind, raw) entries with no
    Spark name, or None when no visible file begins with valid metadata."""
    facts = {"unrelated": 0, "subdirs": 0, "ambiguous": False, "context_ids": 0, "duplicate": None, "gaps": []}
    parts, contexts = [], set()
    for name, kind, raw in files:
        if name.startswith("."):
            continue
        if kind == "dir":
            facts["subdirs"] += 1
            continue
        verdict, meta = first_record(name, raw)
        if verdict == "part":
            parts.append((meta["rollover"], name, raw))
            contexts.add(meta["context_id"])
            if len(parts) > MAX_SEGMENTS:
                raise Fatal("RESOURCE_LIMIT")
        elif verdict == "ambiguous":
            facts["ambiguous"] = True
        else:
            facts["unrelated"] += 1
    if not parts:
        return None
    parts.sort(key=lambda p: (p[0], p[1].encode("utf-8")))
    facts["context_ids"] = len(contexts)
    previous = None
    for ordinal, (number, _, _) in enumerate(parts, start=1):
        if previous is None:
            if number != 0:
                facts["gaps"].append((ordinal, True))
        elif number == previous:
            facts["duplicate"] = "in_read"
        elif number != previous + 1:
            facts["gaps"].append((ordinal, False))
        previous = number
    return facts, [Segment(name, raw) for _, name, raw in parts]


def load_source(path):
    """select (slice 002 contracts/reading-layer.md N6, N7), with every refusal
    the layer makes for every command."""
    if path == "-" or re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", path):
        raise Fatal("UNSUPPORTED_INPUT")
    try:
        info = os.stat(path)
    except FileNotFoundError:
        raise Fatal("INPUT_NOT_FOUND")
    except OSError:
        raise Fatal("INPUT_UNREADABLE")
    if stat.S_ISDIR(info.st_mode):
        return load_directory(path)
    if not stat.S_ISREG(info.st_mode):
        raise Fatal("UNSUPPORTED_INPUT")
    if info.st_size > MAX_INPUT_BYTES:
        raise Fatal("RESOURCE_LIMIT")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        raise Fatal("INPUT_UNREADABLE")
    if data.startswith(tuple(ZIP_SIGNATURES)):
        return load_zip(data)
    name = os.path.basename(path)
    isolated = name.startswith("events_") and event_index(name) is not None
    src = Source("file", [Segment(name, data)], in_progress=name.endswith(".inprogress"), isolated=isolated)
    probe_single(src)
    return src


def probe_single(src):
    """VEN-05: a single file whose first record is metadata numbered above 0."""
    try:
        verdict, meta = first_record(src.segments[0].name, src.segments[0].raw)
    except Fatal:
        return  # select reports the refusal itself
    src.rollover_gap = verdict == "part" and meta["rollover"] > 0


def load_directory(path):
    names = sorted(os.listdir(path), key=os.fsencode)
    if len(names) > MAX_DIRECTORY_ENTRIES:
        raise Fatal("RESOURCE_LIMIT")
    entries = []
    for name in names:
        raw = os.fsencode(name)
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            raise Fatal("UNSAFE_DIRECTORY_ENTRY")
        if len(raw) > MAX_ENTRY_NAME_BYTES:
            raise Fatal("UNSAFE_DIRECTORY_ENTRY")
        mode = os.lstat(os.path.join(path, name)).st_mode
        if stat.S_ISREG(mode):
            entries.append((name, "file"))
        elif stat.S_ISDIR(mode):
            entries.append((name, "dir"))
        else:
            raise Fatal("UNSAFE_DIRECTORY_ENTRY")
    facts, events = classify(entries)
    if facts is None:
        files = []
        for name, kind in entries:
            raw = b""
            if kind == "file" and not name.startswith("."):
                with open(os.path.join(path, name), "rb") as f:
                    raw = f.read()
            files.append((name, kind, raw))
        found = rollover(files)
        if found is None:
            raise Fatal("UNSUPPORTED_LAYOUT")
        return Source("databricks", found[1], found[0])
    segments = []
    for name in order(facts, events):
        full = os.path.join(path, name)
        if os.path.getsize(full) > MAX_INPUT_BYTES:
            raise Fatal("RESOURCE_LIMIT")
        with open(full, "rb") as f:
            segments.append(Segment(name, f.read()))
    return Source("spark", segments, facts, in_progress=facts["in_progress"])


def choose_codec(name, raw, top_level):
    """COD-01: the codec the leading bytes identify, checked against the name."""
    if raw.startswith(tuple(ZIP_SIGNATURES)):
        raise Fatal("ZIP" if top_level else "NESTED_ARCHIVE")
    if raw.startswith(b"\xef\xbb\xbf") and streams.signature_codec(raw[3:19]) is not None:
        raise Fatal("UNSUPPORTED_CODEC")
    found = streams.signature_codec(raw)
    named = suffix_codec(name)
    if found is not None:
        if named is not None and named != found:
            raise Fatal("CODEC_CONFLICT")
        return found
    if named is not None:
        if len(raw) < len(streams.SIGNATURES[named]) and streams.SIGNATURES[named].startswith(raw):
            return named  # empty, or a proper prefix of the signature: truncated
        raise Fatal("CODEC_CONFLICT")
    return "plain"


def sniff_format(data):
    """Research R4 of slice 001 on decoded bytes: a JSON array or a pretty-printed document."""
    body = data[3:] if data.startswith(b"\xef\xbb\xbf") else data
    stripped = body.lstrip(b" \t\r\n")
    if stripped.startswith(b"["):
        raise Fatal("UNSUPPORTED_FORMAT")
    for raw in body.split(b"\n"):
        text = raw.strip(b" \t\r")
        if text:
            if text == b"{":
                raise Fatal("UNSUPPORTED_FORMAT")
            break


def decode_segment(seg, budget):
    """(decoded bytes, fault) for a segment, its codec already chosen."""
    if seg.codec == "plain":
        if len(seg.raw) > budget:
            return seg.raw[:budget], "limit"
        return seg.raw, None
    return streams.decode(seg.codec, seg.raw, budget)


def select_codecs(src):
    """Chooses each read segment's codec and sniffs its decoded start (COD-01,
    COD-09). The format checks apply to the start of the log only, segment 1,
    so that splitting a log at any line leaves its report unchanged (EQ-01)."""
    for k, seg in enumerate(src.segments):
        first = k == 0
        seg.codec = choose_codec(seg.name, seg.raw, False)
        if seg.codec == "plain":
            if first:
                sniff_format(seg.raw)
            continue
        data, fault = streams.decode(seg.codec, seg.raw, MAX_DECODED_BYTES)
        if fault == "limit":
            raise Fatal("RESOURCE_LIMIT")
        if fault == "unsupported":
            raise Fatal("UNSUPPORTED_CODEC")
        if data.startswith(tuple(ZIP_SIGNATURES)):
            raise Fatal("NESTED_ARCHIVE")
        if streams.signature_codec(data) is not None:
            raise Fatal("UNSUPPORTED_CODEC")
        if first:
            sniff_format(data)


def split_lines(data, segment=1, strip_bom=True):
    """Yield ((segment, line), kind, body): kind is record, unterminated or oversized.

    Blank lines (spaces, tabs and CR only) are skipped but still numbered.
    A byte order mark is removed at the start of the log only (segment 1).
    """
    if strip_bom and data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    parts = data.split(b"\n")
    terminated_count = len(parts) - 1
    for i, raw in enumerate(parts):
        if i == terminated_count and raw == b"":
            break
        body = raw[:-1] if raw.endswith(b"\r") else raw
        if len(body) > MAX_LINE_BYTES:
            yield (segment, i + 1), "oversized", None
        elif body.strip(b" \t\r") == b"":
            continue
        else:
            yield (segment, i + 1), ("record" if i < terminated_count else "unterminated"), body


# ---------------------------------------------------------------- ZIP (IN-08 to IN-13; slice 002 ARC-01 to ARC-06)

def load_zip(data):
    """The event members of a ZIP as a Source (data-model ArchiveMember; slice 002 ARC-01).

    A member whose Deflate data is structurally damaged keeps the bytes the
    verification pass decoded and ends replay there (CORRUPT_ARCHIVE_DATA).
    """
    def corrupt():
        return Fatal("CORRUPT_ARCHIVE")

    tail_start = max(0, len(data) - 65557)
    eocd = data.rfind(b"PK\x05\x06", tail_start)
    if eocd < 0 or eocd + 22 > len(data):
        raise corrupt()
    (_, disk, cd_disk, on_disk, total, cd_size, cd_offset,
     comment_len) = struct.unpack_from("<IHHHHIIH", data, eocd)
    if eocd + 22 + comment_len != len(data):
        raise corrupt()
    end_of_cd_area = eocd
    locator = eocd - 20
    if locator >= 0 and data[locator:locator + 4] == b"PK\x06\x07":
        _, z64_disk, z64_offset, disks = struct.unpack_from("<IIQI", data, locator)
        if z64_disk != 0 or disks != 1:
            raise Fatal("UNSUPPORTED_ARCHIVE")
        if z64_offset + 56 > locator or data[z64_offset:z64_offset + 4] != b"PK\x06\x06":
            raise corrupt()
        (_, _, _, _, disk, cd_disk, on_disk, total, cd_size,
         cd_offset) = struct.unpack_from("<IQHHIIQQQQ", data, z64_offset)
        end_of_cd_area = z64_offset
    if disk != 0 or cd_disk != 0 or on_disk != total:
        raise Fatal("UNSUPPORTED_ARCHIVE")
    if total > MAX_ARCHIVE_ENTRIES or cd_size > MAX_CENTRAL_DIRECTORY_BYTES:
        raise Fatal("RESOURCE_LIMIT")
    if cd_offset + cd_size > end_of_cd_area:
        raise corrupt()

    members, pos, end = [], cd_offset, cd_offset + cd_size
    for _ in range(total):
        if pos + 46 > end or data[pos:pos + 4] != b"PK\x01\x02":
            raise corrupt()
        (_, made_by, _, flags, method, _, _, crc, csize, usize, name_len, extra_len,
         comment_len, disk_start, _, ext_attr, offset) = struct.unpack_from(
            "<IHHHHHHIIIHHHHHII", data, pos)
        name = data[pos + 46:pos + 46 + name_len]
        extra = data[pos + 46 + name_len:pos + 46 + name_len + extra_len]
        pos += 46 + name_len + extra_len + comment_len
        if pos > end:
            raise corrupt()
        usize, csize, offset = zip64_extra(extra, usize, csize, offset)
        members.append({"name": name, "made_by": made_by, "flags": flags, "method": method,
                        "crc": crc, "csize": csize, "usize": usize, "ext_attr": ext_attr,
                        "offset": offset, "disk": disk_start})
    if pos != end:
        raise corrupt()

    for m in members:  # OQ-16: per member, in central-directory order
        if unsafe_name(m["name"]) or is_symlink(m):
            raise Fatal("UNSAFE_ARCHIVE_MEMBER")
        if m["flags"] & 0x41 or m["method"] not in (0, 8) or m["disk"] != 0:
            raise Fatal("UNSUPPORTED_ARCHIVE")

    candidates = [m for m in members if not ignored_member(m["name"].decode("utf-8"))]
    for m in candidates:  # OQ-17: layout before ambiguity
        if len(m["name"].decode("utf-8").split("/")) > 2:
            raise Fatal("UNSUPPORTED_LAYOUT")
    if not candidates:
        raise Fatal("NO_USABLE_EVENTS")
    folders = {m["name"].decode("utf-8").rpartition("/")[0] for m in candidates}
    if len(folders) > 1:
        raise Fatal("AMBIGUOUS_ARCHIVE")
    by_name = {m["name"].decode("utf-8").split("/")[-1]: m for m in candidates}
    entries = sorted(((n, "file") for n in by_name), key=lambda e: e[0].encode("utf-8"))
    facts, events = classify(entries)
    rolled = None
    if facts is None and len(candidates) > 1:
        # VEN-04 in a ZIP folder: every member's first record, after the
        # verification pass would have checked it (ARC-02).
        files = []
        for name, _ in entries:
            m = by_name[name]
            if name.lower().endswith(NESTED_SUFFIXES):
                raise Fatal("NESTED_ARCHIVE")
            if m["usize"] > MAX_DECODED_BYTES:
                raise Fatal("RESOURCE_LIMIT")
            files.append((name, "file", zip_member_bytes(data, m, cd_offset)))
        rolled = rollover(files)
        if rolled is None:
            raise Fatal("AMBIGUOUS_ARCHIVE")
    if rolled is not None:
        src = Source("databricks", [], rolled[0])
        names = [s.name for s in rolled[1]]
    elif facts is None:
        names = [entries[0][0]]
        src = Source("file", [], in_progress=names[0].endswith(".inprogress"))
    else:
        names = order(facts, events)
        src = Source("spark", [], facts, in_progress=facts["in_progress"])
    for name in names:
        if name.lower().endswith(NESTED_SUFFIXES):
            raise Fatal("NESTED_ARCHIVE")
        if by_name[name]["usize"] > MAX_DECODED_BYTES:
            raise Fatal("RESOURCE_LIMIT")
    # ARC-02: every member read is verified before any line is replayed.
    for name in names:
        m = by_name[name]
        lh = m["offset"]
        if lh + 30 > cd_offset or data[lh:lh + 4] != b"PK\x03\x04":
            raise corrupt()
        (_, _, l_flags, l_method, _, _, _, _, _, l_name_len, l_extra_len) = struct.unpack_from(
            "<IHHHHHIIIHH", data, lh)
        l_name = data[lh + 30:lh + 30 + l_name_len]
        start = lh + 30 + l_name_len + l_extra_len
        if (l_name != m["name"] or l_method != m["method"] or (l_flags & 0x41) != (m["flags"] & 0x41)
                or start + m["csize"] > cd_offset):
            raise corrupt()
        decoded, damaged = verify_member(m, data[start:start + m["csize"]])
        src.segments.append(Segment(name, decoded, damaged))
    if src.form == "file":
        probe_single(src)
    return src


def zip_member_bytes(data, m, cd_offset):
    """A member's verified bytes, for reading its first record (ARC-02)."""
    lh = m["offset"]
    if lh + 30 > cd_offset or data[lh:lh + 4] != b"PK\x03\x04":
        raise Fatal("CORRUPT_ARCHIVE")
    (_, _, _, _, _, _, _, _, _, l_name_len, l_extra_len) = struct.unpack_from("<IHHHHHIIIHH", data, lh)
    start = lh + 30 + l_name_len + l_extra_len
    decoded, damaged = verify_member(m, data[start:start + m["csize"]])
    return decoded


def zip64_extra(extra, usize, csize, offset):
    pos = 0
    while pos + 4 <= len(extra):
        tag, size = struct.unpack_from("<HH", extra, pos)
        body = extra[pos + 4:pos + 4 + size]
        if tag == 1:
            fields, at = [], 0
            for value in (usize, csize, offset):
                if value == 0xFFFFFFFF:
                    if at + 8 > len(body):
                        raise Fatal("CORRUPT_ARCHIVE")
                    fields.append(struct.unpack_from("<Q", body, at)[0])
                    at += 8
                else:
                    fields.append(value)
            return tuple(fields)
        pos += 4 + size
    if 0xFFFFFFFF in (usize, csize, offset):
        raise Fatal("CORRUPT_ARCHIVE")
    return usize, csize, offset


def unsafe_name(raw):
    if len(raw) > MAX_MEMBER_NAME_BYTES:
        return True
    try:
        name = raw.decode("utf-8")
    except UnicodeDecodeError:
        return True
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in name) or "\\" in name:
        return True
    if name.startswith("/") or re.match(r"[A-Za-z]:", name):
        return True
    parts = name.split("/")
    if name.endswith("/"):
        parts = parts[:-1]
    return any(p in ("", "..") for p in parts)


def is_symlink(m):
    return (m["made_by"] >> 8) == 3 and ((m["ext_attr"] >> 16) & 0o170000) == 0o120000


def ignored_member(name):
    final = name.rstrip("/").split("/")[-1]
    return name.endswith("/") or name.startswith("__MACOSX/") or final.startswith(".")


def verify_member(m, raw):
    """The verification pass (IN-12): (bytes, damaged), or Fatal CORRUPT_ARCHIVE."""
    limit = m["usize"] + 1
    if m["method"] == 0:
        decoded = raw
        if len(decoded) != m["usize"] or zlib.crc32(decoded) != m["crc"]:
            raise Fatal("CORRUPT_ARCHIVE")
        return decoded, False
    d = zlib.decompressobj(-15)
    out = bytearray()
    damaged = False
    consumed = 0
    # One compressed byte at a time, so the bytes emitted before a structural
    # error are kept (a single call discards its output when it raises).
    for i in range(len(raw)):
        try:
            out += d.decompress(raw[i:i + 1], limit - len(out))
        except zlib.error:
            damaged = True
            break
        consumed = i + 1
        if len(out) >= limit:
            raise Fatal("CORRUPT_ARCHIVE")
        if d.eof:
            break
    if not damaged and not d.eof:
        damaged = True  # the data ends before the Deflate stream does
    if not damaged:
        trailing = consumed < len(raw) or d.unused_data
        if trailing or len(out) != m["usize"] or zlib.crc32(bytes(out)) != m["crc"]:
            raise Fatal("CORRUPT_ARCHIVE")
    return bytes(out), damaged


# ================================================================ analyse

def envelope(status, result, warnings=(), omitted=0, error=None, command="analyse"):
    return {"schema_version": SCHEMA_VERSION, "tool_version": TOOL_VERSION,
            "command": command, "status": status, "result": result,
            "warnings": list(warnings), "warnings_omitted": omitted, "error": error}


def message_for(code, command="analyse"):
    """The registry's fixed message; a strict rejection carries its warning's meaning."""
    if code == "USAGE" and command == "diff":
        return DIFF_USAGE_MESSAGE
    if code == "USAGE" and command == "check":
        return CHECK_USAGE_MESSAGE
    return ERRORS[code][1] if code in ERRORS else WARNINGS[code][2]


def exit_for(code):
    """The registry exit of an error code; a strict rejection exits 3."""
    return ERRORS[code][0] if code in ERRORS else 3


def error_envelope(code):
    return envelope("error", None, error={"code": code, "message": message_for(code)})


def stage_codes(findings):
    """(stage_id, attempt_id) -> sorted finding codes, including any beyond the cap."""
    by_stage = {}
    for f in findings:
        by_stage.setdefault((f["stage_id"], f["attempt_id"]), set()).add(f["code"])
    return {k: sorted(v) for k, v in by_stage.items()}


def summary_view(result, ranked, findings, groups, occurrences):
    by_stage = stage_codes(findings)
    longest = []
    for row in ranked[:SUMMARY_STAGES]:
        standout = {}
        for key in STANDOUT_METRICS:
            value = row["metrics"][key]
            if value is not None and value != "0":
                standout[key] = value
        for key in STANDOUT_COUNTS:
            if row["tasks"][key]:
                standout[key] = row["tasks"][key]
        longest.append({
            "stage_id": row["stage_id"], "attempt_id": row["attempt_id"],
            "outcome": row["outcome"], "duration_ms": row["duration_ms"],
            "standout": standout,
            "findings": by_stage.get((row["stage_id"], row["attempt_id"]), []),
        })
    finding_counts = {}
    for f in findings:
        finding_counts[f["code"]] = finding_counts.get(f["code"], 0) + 1
    warning_counts = {g["code"]: g["count"] for g in groups}
    return {
        "coverage": result["coverage"], "runtime_ms": result["runtime_ms"],
        "jobs": result["jobs"], "tasks": result["tasks"],
        "unmeasured_attempts": result["unmeasured_attempts"], "metrics": result["metrics"],
        "stage_count": result["stage_count"], "longest_stages": longest,
        "finding_counts": {k: finding_counts[k] for k in sorted(finding_counts)},
        "warning_counts": warning_counts,
    }


def map_facts(src, reducer):
    """analyse's reading of the layer's facts (slice 002 data-model.md InventoryReport)."""
    if src.form == "spark":
        f = src.facts
        if f["unrelated"] or f["subdirs"] or f["status"] != 1:
            raise Fatal("UNSUPPORTED_LAYOUT")
        if f["events"] == 0:
            raise Fatal("NO_USABLE_EVENTS")
        if f["duplicate"] is not None:
            raise Fatal("DUPLICATE_SEGMENT")
        if f["compacted"]:
            reducer.compacted = True
            reducer.warn("COMPACTED_SOURCE", (1, 0), "inventory")
        for ordinal, _ in f["gaps"]:
            reducer.warn("MISSING_SEGMENT", (ordinal, 0), "inventory")
    if src.form == "databricks":
        f = src.facts
        if f["ambiguous"]:
            raise Fatal("AMBIGUOUS_ORDER")
        if f["unrelated"] or f["subdirs"]:
            raise Fatal("UNSUPPORTED_LAYOUT")
        if f["context_ids"] > 1:
            raise Fatal("MULTIPLE_APPLICATIONS")
        if f["duplicate"] is not None:
            raise Fatal("DUPLICATE_SEGMENT")
        for ordinal, _ in f["gaps"]:
            reducer.warn("MISSING_SEGMENT", (ordinal, 0), "inventory")
    if src.rollover_gap:
        reducer.warn("MISSING_SEGMENT", (1, 0), "inventory")
    if src.isolated:
        reducer.warn("ISOLATED_SEGMENT", (1, 0), "inventory")
    if src.in_progress:
        reducer.warn("IN_PROGRESS_INPUT", None, "eof")


def replay(src, reducer):
    """Replays every segment in read order; answers whether a ZIP member's
    damage stopped it. Codec boundaries follow spec COD-03 and COD-04."""
    budget = MAX_DECODED_BYTES
    last = len(src.segments)
    for ordinal, seg in enumerate(src.segments, start=1):
        reducer.segments_read = ordinal
        data, fault = decode_segment(seg, budget)
        if fault == "limit":
            raise Fatal("RESOURCE_LIMIT")
        if fault == "unsupported":
            raise Fatal("UNSUPPORTED_CODEC")
        budget -= len(data)
        if seg.damaged:
            # Archive damage (IN-12): the complete lines before it, then stop.
            cut = data.rfind(b"\n")
            for loc, kind, body in split_lines(data[:cut + 1], ordinal, ordinal == 1):
                reducer.feed_line(loc, kind, body)
            reducer.warn("CORRUPT_ARCHIVE_DATA", None, "eof")
            return True
        stop = fault in ("corrupt",) or (fault in ("empty", "truncated") and ordinal != last)
        complete = data[:data.rfind(b"\n") + 1]
        boundary = (ordinal, data.count(b"\n") + 0.5)
        for loc, kind, body in split_lines(complete, ordinal, ordinal == 1):
            reducer.feed_line(loc, kind, body)
        if fault is not None:
            if reducer.usable == 0:
                raise Fatal("CORRUPT_STREAM", "read", boundary)
            reducer.warn("CORRUPT_STREAM_DATA" if stop else "TRUNCATED_STREAM", boundary)
            if stop:
                return False
        tail = data[len(complete):]
        if tail:
            for loc, kind, body in split_lines(data, ordinal, ordinal == 1):
                if loc[1] > data.count(b"\n"):
                    reducer.feed_line(loc, kind, body)
    return False


def read_input(path, top_n=5, strict=False):
    """Analyse one input to the end.

    Returns {"error": code} for a fatal input or a strict rejection, and
    otherwise {"error": None, "status", "result" (stages cut to top_n),
    "ranked" (every stage row), "findings" (all, uncapped), "occurrences"}.
    """
    reducer = Reducer()
    fatal = None
    result = ranked = findings = None
    try:
        src = load_source(path)
        select_codecs(src)
        map_facts(src, reducer)
        damaged = replay(src, reducer)
        try:
            result, ranked, findings = finish(reducer, top_n)
        except Fatal as exc:
            if damaged and exc.code == "NO_USABLE_EVENTS":
                raise Fatal("CORRUPT_ARCHIVE")  # decided by the verification pass (IN-12)
            raise
    except Fatal as exc:
        fatal = exc

    if strict:
        code = first_strict_defect(reducer.occurrences, fatal)
        if code is not None:
            return {"error": code}
    if fatal is not None:
        return {"error": fatal.code}
    partial = any(WARNINGS[code][0] for code, _, _ in reducer.occurrences)
    return {"error": None, "status": "partial" if partial else "complete", "result": result,
            "ranked": ranked, "findings": findings, "occurrences": reducer.occurrences}


def analyse(path, top_n=5, view="full", fields=None, strict=False):
    side = read_input(path, top_n, strict)
    if side["error"] is not None:
        return error_envelope(side["error"])
    groups = warning_groups(side["occurrences"])
    result = side["result"]
    if view == "summary":
        return envelope(side["status"], summary_view(result, side["ranked"], side["findings"], groups,
                                                     side["occurrences"]), [], len(groups))
    if view == "fields":
        result = {k: result[k] for k in RESULT_KEYS if k in fields}
    return envelope(side["status"], result, groups[:MAX_WARNING_GROUPS],
                    max(0, len(groups) - MAX_WARNING_GROUPS))


# ================================================================ diff (slice 003)

def delta(before, after, partial=False, untimed=False):
    """Slice 003 data-model.md Delta (spec CMP-03, CMP-04)."""
    out = {"before": before, "after": after, "absolute": None, "percent": None, "reason": None}
    if partial:
        out["reason"] = "PARTIAL_INPUT"
        return out
    if before is None or after is None:
        out["reason"] = "MISSING_METRIC"
        return out
    difference = int(after) - int(before)
    out["absolute"] = str(difference)  # no leading "+" (spec Clarifications, OQ-3)
    if int(before) != 0:
        out["percent"] = two_places(Fraction(100 * difference, int(before)))
    if untimed:
        out["reason"] = "UNTIMED_INTERVALS"
    elif int(before) == 0:
        out["reason"] = "ZERO_BASELINE"
    return out


SIZE_UNITS = {"b": 1, "k": 2 ** 10, "kb": 2 ** 10, "m": 2 ** 20, "mb": 2 ** 20,
              "g": 2 ** 30, "gb": 2 ** 30, "t": 2 ** 40, "tb": 2 ** 40, "p": 2 ** 50, "pb": 2 ** 50}


def setting_meaning(text):
    """Slice 003 data-model.md SettingValue: (kind, value) of a value that passed 001a's grammar."""
    low = text.lower()
    if low in ("true", "false"):
        return ("Boolean", low == "true")
    size = re.fullmatch(r"([0-9]+)([a-z]+)", low)
    if size:
        return ("Size", int(size.group(1)) * SIZE_UNITS[size.group(2)])
    return ("Number", Fraction(Decimal(text)))


def settings_changes(before, after):
    """Slice 003 data-model.md SettingChange list, in allowlist order (spec CMP-07)."""
    changes = []
    for key in SETTING_KEYS:
        a, b = before[key], after[key]
        if a is not None and b is not None and setting_meaning(a) != setting_meaning(b):
            changes.append({"setting": key, "before": a, "after": b})
    return changes


def comparison(a, b):
    """(comparability, reasons, settings_changes) for two analyse results (spec CMP-05 to CMP-07)."""
    reasons = {"WORKLOAD_UNVERIFIED"}
    ia, ib = a["metrics"]["input_bytes"], b["metrics"]["input_bytes"]
    if ia is None or ib is None:
        reasons.add("INPUT_UNKNOWN")
    elif ia != ib:
        reasons.add("INPUT_BYTES_CHANGED")
    va, vb = a["source"]["spark_version"], b["source"]["spark_version"]
    if va is None or vb is None:
        reasons.add("VERSION_UNKNOWN")
    elif va != vb:
        reasons.add("VERSION_CHANGED")
    if a["source"]["family"] != b["source"]["family"]:
        reasons.add("SOURCE_CHANGED")
    changes = settings_changes(a["settings"], b["settings"])
    if changes:
        reasons.add("SETTINGS_CHANGED")
    changing = {"INPUT_BYTES_CHANGED", "VERSION_CHANGED", "SOURCE_CHANGED", "SETTINGS_CHANGED"}
    return ("changed" if reasons & changing else "unverified"), sorted(reasons), changes


def figure(result, key):
    if key == "runtime_ms":
        return result["runtime_ms"]
    if key in WALL_KEYS:
        return result["wall_time"][key]
    return result["metrics"][key]


def deltas(a, b, partial):
    out = {}
    for key in DELTA_KEYS:
        untimed = any(a["wall_time"][c] > 0 or b["wall_time"][c] > 0 for c in UNTIMED_FOR.get(key, ()))
        out[key] = delta(figure(a, key), figure(b, key), partial, untimed)
    return out


def side_summary(side):
    """Slice 003 data-model.md SideSummary."""
    by_stage = stage_codes(side["findings"])
    return {
        "status": side["status"],
        "longest_stages": [
            {"stage_id": row["stage_id"], "attempt_id": row["attempt_id"], "outcome": row["outcome"],
             "duration_ms": row["duration_ms"],
             "findings": by_stage.get((row["stage_id"], row["attempt_id"]), [])}
            for row in side["ranked"][:SUMMARY_STAGES]
        ],
        "finding_count": len(side["findings"]),
        "warning_counts": {g["code"]: g["count"] for g in warning_groups(side["occurrences"])},
    }


def diff_error(code, side):
    return envelope("error", None, command="diff",
                    error={"code": code, "message": message_for(code, "diff"), "side": side})


def diff(baseline, candidate, view="full", fields=None, strict=False):
    """The diff envelope (contracts/cli.md "Order of work and precedence")."""
    base = read_input(baseline, DIFF_ROWS, strict)
    if base["error"] is not None:
        return diff_error(base["error"], "baseline")  # the candidate is never opened
    cand = read_input(candidate, DIFF_ROWS, strict)
    if cand["error"] is not None:
        return diff_error(cand["error"], "candidate")  # even over a partial baseline
    a, b = base["result"], cand["result"]
    partial = base["status"] == "partial" or cand["status"] == "partial"
    comparability, reasons, changes = comparison(a, b)
    full = {"baseline": a, "candidate": b, "comparability": comparability, "reasons": reasons,
            "settings_changes": changes, "deltas": deltas(a, b, partial),
            "efficiency_deltas": efficiency_deltas(a, b, partial)}
    groups = (warning_groups(base["occurrences"], "baseline")
              + warning_groups(cand["occurrences"], "candidate"))
    status = "inconclusive" if partial else "complete"
    if view == "summary":
        summary = {
            "comparability": comparability, "reasons": reasons,
            "runtime_ms": full["deltas"]["runtime_ms"],
            "stage_covered_ms": full["deltas"]["stage_covered_ms"],
            "outside_stages_ms": full["deltas"]["outside_stages_ms"],
            "deltas": {k: full["deltas"][k] for k in METRIC_KEYS
                       if full["deltas"][k]["reason"] == "MISSING_METRIC"
                       or full["deltas"][k]["absolute"] not in (None, "0")},
            "baseline": side_summary(base), "candidate": side_summary(cand),
        }
        return envelope(status, summary, [], len(groups), command="diff")
    if view == "fields":
        full = {k: full[k] for k in DIFF_KEYS if k in fields}
    return envelope(status, full, groups[:MAX_WARNING_GROUPS],
                    max(0, len(groups) - MAX_WARNING_GROUPS), command="diff")


def diff_exit(document):
    """Slice 003 data-model.md Outcome and exit mapping for diff."""
    if document["status"] == "complete":
        return 0
    if document["status"] == "inconclusive":
        return 4
    return exit_for(document["error"]["code"])


# ================================================================ check (slice 005)

# specs/005-check data-model.md LimitDef, in evaluation and output order:
# (name, flag, figure, kind, delta key or None for the failed-attempt count).
LIMITS = [
    ("max_runtime_increase_pct", "--max-runtime-increase-pct", "runtime_ms", "pct", "runtime_ms"),
    ("max_stage_covered_increase_pct", "--max-stage-covered-increase-pct", "wall_time.stage_covered_ms", "pct",
     "stage_covered_ms"),
    ("max_disk_spill_increase_pct", "--max-disk-spill-increase-pct", "metrics.disk_spill_bytes", "pct",
     "disk_spill_bytes"),
    ("max_disk_spill_increase_bytes", "--max-disk-spill-increase-bytes", "metrics.disk_spill_bytes", "abs",
     "disk_spill_bytes"),
    ("max_failed_attempts_increase", "--max-failed-attempts-increase", "tasks.failed", "abs", None),
]
LIMIT_FLAGS = {flag: i for i, (_, flag, _, _, _) in enumerate(LIMITS)}
CHANGING_REASONS = {"INPUT_BYTES_CHANGED", "VERSION_CHANGED", "SOURCE_CHANGED", "SETTINGS_CHANGED"}
CHECK_KEYS = DIFF_KEYS + ["policy"]


def parse_limit(kind, text):
    """Spec POL-01: a percentage in hundredths, or an absolute integer; None if invalid."""
    if kind == "pct":
        m = re.fullmatch(r"(0|[1-9][0-9]{0,4})(?:\.([0-9]{1,2}))?", text)
        if not m:
            return None
        hundredths = int(m.group(1)) * 100 + int((m.group(2) or "").ljust(2, "0"))
        return hundredths if hundredths <= 1000000 else None
    if not re.fullmatch(r"0|[1-9][0-9]*", text) or int(text) > 2 ** 64 - 1:
        return None
    return int(text)


def limit_text(kind, value):
    return "%d.%02d" % divmod(value, 100) if kind == "pct" else str(value)


def policy(full, partial, comparable, given):
    """Spec POL-05 to POL-13 over the full diff result `full`; `given` is
    {LIMITS index: parsed value}. Returns (policy object, verdict)."""
    a, b = full["baseline"], full["candidate"]
    reasons = set()
    if partial:
        reasons.add("PARTIAL_INPUT")
    if not comparable:
        reasons.add("COMPARABLE_NOT_ASSERTED")
    reasons |= CHANGING_REASONS & set(full["reasons"])
    if a["runtime_ms"] == "0":
        reasons.add("ZERO_BASELINE")
    if a["jobs"]["succeeded"] == 0 or b["jobs"]["succeeded"] == 0:
        reasons.add("NO_SUCCESSFUL_JOB")
    if a["jobs"]["failed"] > 0 or b["jobs"]["failed"] > 0:
        reasons.add("FAILED_JOB")
    limits = []
    for i, (name, _, figure, kind, key) in enumerate(LIMITS):
        if i not in given:
            continue
        value = given[i]
        if key is not None:
            d = full["deltas"][key]
        else:
            d = delta(str(a["tasks"]["failed"]), str(b["tasks"]["failed"]), partial)
        if reasons or d["reason"] in ("PARTIAL_INPUT", "MISSING_METRIC", "UNTIMED_INTERVALS") \
                or (kind == "pct" and d["reason"] == "ZERO_BASELINE"):
            verdict = "inconclusive"
        else:
            change, before = int(d["absolute"]), int(d["before"])
            over = 10000 * change > value * before if kind == "pct" else change > value
            verdict = "breach" if over else "pass"
        limits.append({"name": name, "figure": figure, "limit": limit_text(kind, value),
                       "before": d["before"], "after": d["after"], "absolute": d["absolute"],
                       "percent": d["percent"], "verdict": verdict, "reason": d["reason"]})
    verdicts = [x["verdict"] for x in limits]
    if reasons:
        verdict = "inconclusive"
    elif "breach" in verdicts:
        verdict = "breach"
    elif "inconclusive" in verdicts:
        verdict = "inconclusive"
    else:
        verdict = "pass"
    runtime = given.get(0)
    return ({"comparable": comparable, "verdict": verdict, "reasons": sorted(reasons),
             "max_runtime_increase_pct": None if runtime is None else limit_text("pct", runtime),
             "limits": limits}, verdict)


def check_error(code, side):
    return envelope("error", None, command="check",
                    error={"code": code, "message": message_for(code, "check"), "side": side})


CHECK_STATUS = {"pass": "complete", "breach": "breach", "inconclusive": "inconclusive"}


def check(baseline, candidate, comparable, given, view="full", fields=None, strict=False):
    """The check envelope: diff's envelope for the same view, with `policy`
    appended to the result (spec CHK-04 to CHK-06)."""
    full = diff(baseline, candidate, strict=strict)
    if full["status"] == "error":
        return check_error(full["error"]["code"], full["error"]["side"])
    shown = diff(baseline, candidate, view="summary" if view == "summary" else "full", strict=strict)
    pol, verdict = policy(full["result"], full["status"] == "inconclusive", comparable, given)
    document = dict(shown, command="check", status=CHECK_STATUS[verdict])
    result = dict(shown["result"])
    result["policy"] = pol
    if view == "fields":
        result = {k: result[k] for k in CHECK_KEYS if k in fields}
    document["result"] = result
    return document


def check_exit(document):
    if document["status"] == "complete":
        return 0
    if document["status"] == "breach":
        return 5
    if document["status"] == "inconclusive":
        return 4
    return exit_for(document["error"]["code"])


# ================================================================ command line

class Usage(Exception):
    def __init__(self, json_mode=True):
        super().__init__("usage")
        self.json_mode = json_mode


def parse_analyse_args(args):
    """contracts/cli.md parsing for analyse, with --json implied. Returns kwargs or Usage."""
    path, top, view, fields, strict = None, None, "full", None, False
    seen, i, options_done = set(), 0, False
    while i < len(args):
        arg = args[i]
        if not options_done and arg == "--":
            options_done = True
        elif not options_done and arg.startswith("-") and arg != "-":
            if arg in seen:
                raise Usage()
            seen.add(arg)
            if arg == "--json":
                pass
            elif arg == "--strict":
                strict = True
            elif arg == "--summary":
                view = "summary"
            elif arg == "--top":
                i += 1
                if i >= len(args) or not re.fullmatch(r"[1-9][0-9]*", args[i]) or int(args[i]) > 100:
                    raise Usage()
                top = int(args[i])
            elif arg == "--fields":
                i += 1
                if i >= len(args):
                    raise Usage()
                names = args[i].split(",")
                if any(n not in RESULT_KEYS for n in names) or len(set(names)) != len(names):
                    raise Usage()
                view, fields = "fields", names
            else:
                raise Usage()
        elif path is None:
            path = arg
        else:
            raise Usage()
        i += 1
    if path is None or ("--summary" in seen and ("--top" in seen or "--fields" in seen)):
        raise Usage()
    return {"path": path, "top_n": top or 5, "view": view, "fields": fields, "strict": strict}


def run_analyse(args):
    try:
        kwargs = parse_analyse_args(args)
    except Usage:
        return error_envelope("USAGE")
    return analyse(**kwargs)


def parse_diff_args(args):
    """Slice 003 contracts/cli.md "Parsing rules for diff". Returns kwargs or raises Usage,
    whose json_mode says whether --json appeared before any --."""
    before_dashes = args[:args.index("--")] if "--" in args else args
    json_mode = "--json" in before_dashes
    paths, view, fields, strict = [], "full", None, False
    seen, i, options_done = set(), 0, False
    while i < len(args):
        arg = args[i]
        if not options_done and arg == "--":
            options_done = True
        elif not options_done and arg.startswith("-") and arg != "-":
            if arg in seen:
                raise Usage(json_mode)
            seen.add(arg)
            if arg == "--json":
                pass
            elif arg == "--strict":
                strict = True
            elif arg == "--summary":
                view = "summary"
            elif arg == "--fields":
                i += 1
                if i >= len(args):
                    raise Usage(json_mode)
                names = args[i].split(",")
                if any(n not in DIFF_KEYS for n in names) or len(set(names)) != len(names):
                    raise Usage(json_mode)
                view, fields = "fields", names
            else:
                raise Usage(json_mode)  # --top, --help beside other arguments, or an unknown option
        else:
            paths.append(arg)
        i += 1
    if len(paths) != 2 or ("--summary" in seen and "--fields" in seen):
        raise Usage(json_mode)
    if "--fields" in seen and not json_mode:
        raise Usage(json_mode)
    return {"baseline": paths[0], "candidate": paths[1], "view": view, "fields": fields,
            "strict": strict}


def run_diff(args):
    """(document, exit): the document is None for a text-mode usage error, which writes
    only to stderr."""
    try:
        kwargs = parse_diff_args(args)
    except Usage as usage:
        return (diff_error("USAGE", None) if usage.json_mode else None), 2
    document = diff(**kwargs)
    return document, diff_exit(document)


def parse_check_args(args):
    """Slice 005 contracts/cli.md "Parsing rules for check". Returns kwargs or
    raises Usage, whose json_mode says whether --json appeared before any --."""
    before_dashes = args[:args.index("--")] if "--" in args else args
    json_mode = "--json" in before_dashes
    paths, view, fields, strict, comparable, given = [], "full", None, False, False, {}
    seen, i, options_done = set(), 0, False
    while i < len(args):
        arg = args[i]
        if not options_done and arg == "--":
            options_done = True
        elif not options_done and arg.startswith("-") and arg != "-":
            if arg in seen:
                raise Usage(json_mode)
            seen.add(arg)
            if arg == "--json":
                pass
            elif arg == "--strict":
                strict = True
            elif arg == "--comparable":
                comparable = True
            elif arg == "--summary":
                view = "summary"
            elif arg == "--fields":
                i += 1
                if i >= len(args):
                    raise Usage(json_mode)
                names = args[i].split(",")
                if any(n not in CHECK_KEYS for n in names) or len(set(names)) != len(names):
                    raise Usage(json_mode)
                view, fields = "fields", names
            elif arg in LIMIT_FLAGS:
                i += 1
                index = LIMIT_FLAGS[arg]
                value = parse_limit(LIMITS[index][3], args[i]) if i < len(args) else None
                if value is None:
                    raise Usage(json_mode)
                given[index] = value
            else:
                raise Usage(json_mode)  # --top, --help beside other arguments, or an unknown option
        else:
            paths.append(arg)
        i += 1
    if len(paths) != 2 or ("--summary" in seen and "--fields" in seen):
        raise Usage(json_mode)
    if "--fields" in seen and not json_mode:
        raise Usage(json_mode)
    if 0 not in given:  # escalation E1: the runtime limit stays required
        raise Usage(json_mode)
    return {"baseline": paths[0], "candidate": paths[1], "comparable": comparable, "given": given,
            "view": view, "fields": fields, "strict": strict}


def run_check(args):
    """(document, exit): None for a text-mode usage error."""
    try:
        kwargs = parse_check_args(args)
    except Usage as usage:
        return (check_error("USAGE", None) if usage.json_mode else None), 2
    document = check(**kwargs)
    return document, check_exit(document)


def dumps(document):
    return json.dumps(document, separators=(",", ":"), ensure_ascii=False)


def main(argv):
    if argv and argv[0] == "analyse":
        print(dumps(run_analyse(argv[1:])))
        return 0
    if argv[:1] == ["diff"] and argv[1:] in (["--help"], ["-h"]):
        print("diff --help is text; the oracle does not render it (contracts/fields.md is its source).",
              file=sys.stderr)
        return 0
    if argv and argv[0] == "diff":
        document, code = run_diff(argv[1:])
        if document is not None:
            print(dumps(document))
        return code
    if argv and argv[0] == "check":
        document, code = run_check(argv[1:])
        if document is not None:
            print(dumps(document))
        return code
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
