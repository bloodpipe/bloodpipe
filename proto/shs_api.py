"""Answer Spark History Server 4.1.4 `/api/v1` read requests from event logs, with no JVM.

`Server(path)` takes one event log (a file or a rolling `eventlog_v2_*`
directory) or a directory of logs, as `spark.history.fs.logDirectory`, and
`get(path_and_query)` returns (status, content_type, body_bytes) exactly as the
History Server would. Ports AppStatusStore, the v1 resource classes and
FsHistoryProvider's listing from Spark's source at v4.1.4. See
docs/shs-compatibility.md for the endpoint list and every known difference.
"""

import io
import os
import re
import sys
import time
import urllib.parse
import zipfile

import shs_jackson as J
import shs_replay as R
import shs_sql as Q
from shs_status import AppStatusListener, Store, TM_INDEX

REPARSE_CHUNK = 1024 * 1024
REDACT = re.compile(r"(?i)secret|password|token|access[.]?key|credential")
REDACTED = "*********(redacted)"
INT_MAX = (1 << 31) - 1
PREFIXES = ('{"Event":"SparkListenerApplicationStart"', '{"Event":"SparkListenerApplicationEnd"',
            '{"Event":"SparkListenerLogStart"', '{"Event":"SparkListenerEnvironmentUpdate"')


class HttpError(Exception):
    def __init__(self, status, msg, ctype="text/plain"):
        super().__init__(msg)
        self.status, self.msg, self.ctype = status, msg, ctype


def not_found(msg):
    return HttpError(404, msg)


JERSEY_404 = HttpError(404, "", "text/html")


# ---------------------------------------------------------------- listing

class Halt(Exception):
    pass


class Listing:
    """FsHistoryProvider.AppListingListener."""

    def __init__(self, src, clock):
        self.src, self.clock = src, clock
        self.id = self.name = None
        self.attempt = None
        self.start = -1
        self.end = -1
        self.last_updated = -1
        self.duration = 0
        self.user = None
        self.completed = False
        self.version = ""
        self.got_env = False
        self.halt_enabled = False
        self.halted = False

    def on(self, kind, ev):
        if kind == "SparkListenerApplicationStart":
            self.id, self.name = ev["id"], ev["name"]
            self.attempt, self.start = ev["attempt"], ev["time"]
            self.last_updated = self.clock
            self.user = ev["user"]
            self.check()
        elif kind == "SparkListenerApplicationEnd":
            self.end = ev["time"]
            self.last_updated = self.src.modification_time
            self.duration = ev["time"] - self.start
            self.completed = True
        elif kind == "SparkListenerEnvironmentUpdate":
            if not self.got_env:
                self.got_env = True
                self.check()
        elif kind == "SparkListenerLogStart":
            self.version = ev["version"]

    def check(self):
        if self.halt_enabled and not self.halted and self.id is not None and self.got_env:
            self.halted = True
            raise Halt()

    def attempt_info(self):
        return {"attemptId": self.attempt, "startTime": self.start, "endTime": self.end,
                "lastUpdated": self.last_updated, "duration": self.duration, "sparkUser": self.user,
                "completed": self.completed, "appSparkVersion": self.version}


def replay_lines(lines, handlers, maybe_truncated, accept=None):
    """ReplayListenerBus.replayEntries for one file. Returns False when replay stops early."""
    lines = [x for x in lines if accept is None or accept(x)]
    for i, raw in enumerate(lines):
        last = i == len(lines) - 1
        try:
            node = R.parse_line(raw)
            kind, ev = R.decode(node)
        except R.Unknown:
            continue
        except R.JsonFault:
            if maybe_truncated and last:
                continue
            raise
        except Halt:
            return False
        except (R.ParseFault, KeyError, TypeError, ValueError, AttributeError) as e:
            replay_lines.last_error = "line %d: %s" % (i + 1, e)
            return False
        for h in handlers:
            try:
                h(kind, ev)
            except Halt:
                return False
            except Exception as e:  # ListenerBus logs and continues with the next listener
                replay_lines.listener_errors.append("%s: %r" % (kind, e))
    return True


replay_lines.listener_errors = []
replay_lines.last_error = None


def _file_lines(path):
    data, _ = R._open_decoded(path)
    parts = data.split(b"\n")
    if parts and parts[-1] == b"":
        parts.pop()
    return parts, data


def _prefix_ok(raw):
    try:
        s = raw.decode("utf-8", "replace")
    except Exception:
        return False
    return s.startswith(PREFIXES)


def build_listing(src, strict=True):
    """Run the listing parse. `strict` applies the History Server's raw-prefix event filter."""
    lst = Listing(src, src.modification_time)
    accept = _prefix_ok if strict else (lambda raw: any(k in raw[:80] for k in
                                                         (b"ApplicationStart", b"ApplicationEnd", b"LogStart",
                                                          b"EnvironmentUpdate")))
    maybe_trunc = not src.completed

    def run(enable_opt):
        nonlocal lst
        lst = Listing(src, src.modification_time)
        lst.halt_enabled = enable_opt
        handler = [lst.on]
        for f in src.files:
            parts, _ = _file_lines(f)
            if not replay_lines(parts, handler, maybe_trunc, accept):
                break
        look_for_end = enable_opt
        if look_for_end and lst.id is not None:
            last = src.files[-1]
            parts, data = _file_lines(last)
            target = os.path.getsize(last) - REPARSE_CHUNK
            if target > 0:
                pos = target - 1
                nl = data.find(b"\n", pos)
                tail = data[nl + 1:] if nl >= 0 else b""
                tparts = tail.split(b"\n")
                if tparts and tparts[-1] == b"":
                    tparts.pop()
            else:
                tparts = parts
            replay_lines(tparts, handler, maybe_trunc, accept)
        return look_for_end

    replay_lines.last_error = None
    look = run(True)
    if lst.id is not None and look and not lst.completed:
        run(False)
    if lst.id is None:
        lst.failure = ("the application start event could not be decoded (%s)" % replay_lines.last_error
                       if replay_lines.last_error else "it has no application start event with an application ID")
    return lst


# ---------------------------------------------------------------- one attempt

class Attempt:
    def __init__(self, src, listing, lenient):
        self.src, self.listing, self.lenient = src, listing, lenient
        self._store = None
        self.replay_error = None
        self.fatal = None

    def store(self):
        if self._store is None:
            st = Store()
            app = AppStatusListener(st, self.listing.last_updated)
            sql = Q.SQLListener(st)
            handlers = [app.handle, sql.handle]
            replay_lines.listener_errors = []
            replay_lines.last_error = None
            for f in self.src.files:
                parts, _ = _file_lines(f)
                try:
                    ok = replay_lines(parts, handlers, not self.src.completed)
                except R.JsonFault as e:
                    self.fatal = ("Request failed: %s is not valid JSON (%s). Its name does not mark it as "
                                  "in progress, so the History Server does not skip a damaged last line, and it "
                                  "cannot build this application's data." % (os.path.basename(f), e))
                    break
                if not ok:
                    self.replay_error = replay_lines.last_error or "replay stopped"
                    break
            for fl in st.flushers:
                fl()
            st.listener = app
            st.listener_errors = list(replay_lines.listener_errors)
            self._store = st
        if self.fatal:
            raise HttpError(500, self.fatal)
        if self.lenient and self.replay_error:
            raise HttpError(503, "This log cannot be loaded by the Spark History Server, and replay "
                                 "stopped early (%s), so no answer is given." % self.replay_error)
        return self._store


# ---------------------------------------------------------------- server

def _is_log(path):
    name = os.path.basename(path)
    if os.path.isdir(path):
        return name.startswith("eventlog_v2_")
    return not name.startswith(".")


class Server:
    def __init__(self, path, clock=None):
        self.apps = {}
        self.notes = []
        self.unlisted = []
        self.single = os.path.isfile(path) or R.is_rolling_dir(path)
        paths = [path] if (os.path.isfile(path) or R.is_rolling_dir(path)) else \
            [os.path.join(path, n) for n in sorted(os.listdir(path)) if _is_log(os.path.join(path, n))]
        for p in paths:
            try:
                src = R.LogSource(p)
                lst = build_listing(src, strict=True)
                lenient = False
                if lst.id is None:
                    lst = build_listing(src, strict=False)
                    lenient = True
                    if lst.id is None:
                        self.unlisted.append((os.path.basename(p), lst.failure))
                        self.notes.append("%s: cannot be listed: %s" % (os.path.basename(p), lst.failure))
                        continue
                    self.notes.append("%s: the History Server cannot list this log; answered by the prototype "
                                      "only if it replays cleanly" % os.path.basename(p))
            except (R.LogError, OSError) as e:
                self.notes.append("%s: %s" % (os.path.basename(p), e))
                continue
            entry = self.apps.setdefault(lst.id, {"name": lst.name, "attempts": []})
            entry["name"] = lst.name
            entry["attempts"] = [a for a in entry["attempts"] if a.listing.attempt != lst.attempt]
            entry["attempts"].append(Attempt(src, lst, lenient))
            entry["attempts"].sort(key=lambda a: -a.listing.start)

    # -------------------------------------------------------- application info

    @staticmethod
    def attempt_json(l):
        a = l.attempt_info()
        return {"attemptId": a["attemptId"], "startTime": J.date(a["startTime"]),
                "endTime": J.date(a["endTime"]), "lastUpdated": J.date(a["lastUpdated"]),
                "duration": a["duration"], "sparkUser": a["sparkUser"], "completed": a["completed"],
                "appSparkVersion": a["appSparkVersion"], "endTimeEpoch": a["endTime"],
                "lastUpdatedEpoch": a["lastUpdated"], "startTimeEpoch": a["startTime"]}

    def app_json(self, aid):
        e = self.apps[aid]
        return {"id": aid, "name": e["name"], "attempts": [self.attempt_json(a.listing) for a in e["attempts"]]}

    def app_list(self, q):
        statuses = [_enum(s, ["COMPLETED", "RUNNING"]) for s in q.get("status", [])]
        mind = _date_param(q, "minDate", "2010-01-01")
        maxd = _date_param(q, "maxDate", "3000-01-01")
        mine = _date_param(q, "minEndDate", "2010-01-01")
        maxe = _date_param(q, "maxEndDate", "3000-01-01")
        limit = _int(q["limit"][0]) if "limit" in q else INT_MAX
        inc_c = not statuses or "COMPLETED" in statuses
        inc_r = not statuses or "RUNNING" in statuses
        now = int(time.time() * 1000)
        apps = sorted(self.apps, key=lambda a: (self.apps[a]["attempts"][0].listing.end, J.java_str_key(a)),
                      reverse=True)
        out = []
        for aid in apps:
            ats = [a.listing for a in self.apps[aid]["attempts"]]
            running = not ats or not ats[0].completed

            def in_range(a):
                ok_start = mind <= a.start <= maxd
                ok_run = running and maxe > now
                ok_done = (not running) and mine <= a.end <= maxe
                return ok_start and (ok_run or ok_done)
            if ((not running and inc_c) or (running and inc_r)) and any(in_range(a) for a in ats):
                out.append(self.app_json(aid))
                if len(out) >= limit:
                    break
        return out

    # -------------------------------------------------------- routing

    def get(self, target):
        try:
            status, ctype, body = 200, "application/json", self.route(target)
            if isinstance(body, bytes):
                return 200, "application/octet-stream", body
            return status, ctype, J.dumps(resolve(body)).encode("utf-8")
        except HttpError as e:
            return e.status, e.ctype, e.msg.encode("utf-8")

    def route(self, target):
        u = urllib.parse.urlsplit(target)
        path = u.path
        if path.startswith("/api/v1"):
            path = path[len("/api/v1"):]
        q = urllib.parse.parse_qs(u.query, keep_blank_values=True)
        parts = [urllib.parse.unquote(p) for p in path.strip("/").split("/")] if path.strip("/") else []
        if parts == ["version"]:
            return {"spark": "4.1.4"}
        if not parts or parts[0] != "applications":
            raise JERSEY_404
        if len(parts) == 1:
            return self.app_list(q)
        aid = parts[1]
        rest = parts[2:]
        if not rest:
            if aid not in self.apps:
                raise not_found("unknown app: " + aid)
            return self.app_json(aid)
        if rest[0] in SUBRESOURCES:
            return self.resource(aid, None, rest, q)
        att = rest[0]
        rest = rest[1:]
        if not rest:
            for a in self.apps.get(aid, {}).get("attempts", []):
                if a.listing.attempt == att:
                    return self.attempt_json(a.listing)
            raise not_found("unknown app %s, attempt %s" % (aid, att))
        if rest[0] in SUBRESOURCES:
            return self.resource(aid, att, rest, q)
        raise JERSEY_404

    def attempt(self, aid, att):
        for a in self.apps.get(aid, {}).get("attempts", []):
            if a.listing.attempt == att:
                return a
        raise not_found("no such app: %s" % (aid if att is None else aid + "/" + att))

    def resource(self, aid, att, rest, q):
        head = rest[0]
        if head == "logs" and len(rest) == 1:
            return self.logs(aid, att)
        a = self.attempt(aid, att)
        try:
            st = a.store()
        except HttpError as e:
            # Jersey matches the path and converts parameters before the application is loaded.
            try:
                self._dispatch(rest, q, Store(), a)
            except HttpError as e2:
                if e2 is JERSEY_404:
                    raise e2
            raise e
        return self._dispatch(rest, q, st, a)

    def _dispatch(self, rest, q, st, a):
        head = rest[0]
        V = View(st, a)
        if head == "jobs":
            if len(rest) == 1:
                return V.jobs([_enum(s, ["RUNNING", "SUCCEEDED", "FAILED", "UNKNOWN"]) for s in q.get("status", [])])
            if len(rest) == 2 and re.fullmatch(r"\d+", rest[1]):
                jid = _int(rest[1])
                j = st.kind("job").get(jid)
                if j is None:
                    raise not_found("unknown job: %d" % jid)
                return j["info"]
        elif head == "executors":
            if len(rest) == 1:
                return V.executors(True)
            if len(rest) == 3 and rest[2] == "threads":
                eid = rest[1]
                if eid != "driver" and not eid.isdigit():
                    raise HttpError(400, "Invalid executorId: neither 'driver' nor number.")
                raise HttpError(503, "Thread dumps not available through the history server.")
        elif head == "threads" and len(rest) == 1:
            eid = (q.get("executorId") or [None])[0]
            if eid is None or (eid != "driver" and not eid.isdigit()):
                raise HttpError(400, "Invalid executorId: neither 'driver' nor number.")
            raise HttpError(503, "Thread dumps not available through the history server.")
        elif head == "allexecutors" and len(rest) == 1:
            return V.executors(False)
        elif head == "allmiscellaneousprocess" and len(rest) == 1:
            return [p["info"] for _, p in sorted(st.kind("process").items(), key=lambda kv: J.java_str_key(kv[0]))]
        elif head == "stages":
            return V.stages(rest[1:], q)
        elif head == "storage" and len(rest) >= 2 and rest[1] == "rdd":
            if len(rest) == 2:
                return [r["info"] for k, r in sorted(st.kind("rdd").items()) if len(r["info"]["partitions"]) > 0]
            if len(rest) == 3 and re.fullmatch(r"\d+", rest[2]):
                rid = _int(rest[2])
                r = st.kind("rdd").get(rid)
                if r is None:
                    raise not_found("no rdd found w/ id %d" % rid)
                return r["info"]
        elif head == "environment" and len(rest) == 1:
            return V.environment()
        elif head == "sql":
            return V.sql(rest[1:], q)
        elif head == "streaming":
            sub = "/".join(rest[1:])
            if re.fullmatch(r"statistics|receivers|receivers/\d+|batches|batches/\d+|batches/\d+/operations"
                            r"|batches/\d+/operations/\d+", sub):
                # The DStream listener exists only in a live application.
                raise not_found("no streaming listener attached to " + (a.listing.name or ""))
        raise JERSEY_404

    def logs(self, aid, att):
        app = self.apps.get(aid, {"attempts": []})
        has = {a.listing.attempt for a in app["attempts"]}
        if att is None and None not in has:
            # For backwards compatibility the History Server retries with attempt "1".
            if "1" not in has:
                raise not_found("no such app: %s/1" % aid)
        elif att is not None and att not in has:
            raise not_found("no such app: %s/%s" % (aid, att))
        ats = app["attempts"] if att is None else [a for a in app["attempts"] if a.listing.attempt == att]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for a in ats:
                src = a.src
                if src.last_index is None:
                    z.write(src.path, src.root_name)
                else:
                    z.writestr(src.root_name + "/", b"")
                    for f in src.all_files:
                        z.write(f, src.root_name + "/" + os.path.basename(f))
        return buf.getvalue()


SUBRESOURCES = {"jobs", "executors", "threads", "allexecutors", "allmiscellaneousprocess", "stages",
                "storage", "environment", "logs", "sql", "streaming"}


def _int(s):
    try:
        v = int(s)
    except (TypeError, ValueError):
        raise JERSEY_404
    if not -(1 << 31) <= v <= INT_MAX:
        raise JERSEY_404
    return v


def _bool(q, key, default):
    if key not in q:
        return default
    return q[key][0].lower() == "true"


def _enum(s, values, alt=None):
    u = s.upper()
    if alt and s.lower() in alt:
        return alt[s.lower()]
    if u in values:
        return u
    raise JERSEY_404


def _date_param(q, key, default):
    v = q[key][0] if key in q else default
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\.(\d{3})GMT", v)
    import calendar
    if m:
        y, mo, d, h, mi, s, ms = map(int, m.groups())
        return calendar.timegm((y, mo, d, h, mi, s)) * 1000 + ms
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        return calendar.timegm((int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0)) * 1000
    raise HttpError(400, "Couldn't parse date: " + v)


def _quantiles(q, key, default):
    s = q[key][0] if key in q else default
    out = []
    for p in s.split(","):
        try:
            out.append(float(p))
        except ValueError:
            raise HttpError(400, 'Bad value for parameter "quantiles".  Expected a double, got "%s"' % p)
    return out


def resolve(v):
    if isinstance(v, R.ExecutorMetrics):
        return v.to_json()
    if hasattr(v, "value") and hasattr(v, "block"):
        return v.value
    if isinstance(v, dict):
        return {k: resolve(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [resolve(x) for x in v]
    return v


# ---------------------------------------------------------------- AppStatusStore

TASK_METRIC_JSON = [
    ("executorDeserializeTime", None), ("executorDeserializeCpuTime", None), ("executorRunTime", None),
    ("executorCpuTime", None), ("resultSize", None), ("jvmGcTime", None), ("resultSerializationTime", None),
    ("memoryBytesSpilled", None), ("diskBytesSpilled", None), ("peakExecutionMemory", None),
]


def _sorted_stage_keys(st):
    return sorted(st.kind("stage"))


class View:
    def __init__(self, st, attempt):
        self.st, self.attempt = st, attempt
        self.now = attempt.listing.last_updated if not attempt.listing.completed else attempt.src.modification_time

    # jobs
    def jobs(self, statuses):
        js = [self.st.kind("job")[k]["info"] for k in sorted(self.st.kind("job"), reverse=True)]
        return [j for j in js if not statuses or j["status"] in statuses]

    # executors
    def executors(self, active_only):
        ex = list(self.st.kind("executor").values())
        if active_only:
            ex = sorted([e for e in ex if e["info"]["isActive"]], key=lambda e: J.java_str_key(e["info"]["id"]),
                        reverse=True)
        else:
            ex = sorted(ex, key=lambda e: J.java_str_key(e["info"]["id"]))
        out = []
        for e in ex:
            i = e["info"]
            if i["id"] == "fallback":
                continue
            if i["id"] == "driver":
                i = dict(i)
                app = self.st.kind("appinfo")
                if app:
                    a = list(app.values())[0]["attempts"][0]
                    end, start = a["endTime"], a["startTime"]
                    i["totalDuration"] = (self.now - start) if end < 0 else (end - start) if end != 0 else i["totalDuration"]
                if i["peakMemoryMetrics"] is not None:
                    i["totalGCTime"] = i["peakMemoryMetrics"].get("TotalGCTime")
            out.append(i)
        return out

    # environment
    def environment(self):
        env = self.st.kind("env").get("env")
        if env is None:
            raise not_found("no such app: %s" % self.attempt.listing.id)

        def red(kvs):
            out = []
            for k, v in sorted(dict(kvs).items(), key=lambda kv: J.java_str_key(kv[0])):
                if REDACT.search(k) or (v is not None and REDACT.search(v)):
                    v = REDACTED
                out.append([k, v])
            return out
        rps = [self.st.kind("rp")[k] for k in sorted(self.st.kind("rp"))]
        return {"runtime": env["runtime"], "sparkProperties": red(env["sparkProperties"]),
                "hadoopProperties": red(env["hadoopProperties"]), "systemProperties": red(env["systemProperties"]),
                "metricsProperties": red(env["metricsProperties"]),
                "classpathEntries": [[k, v] for k, v in sorted(dict(env["classpathEntries"]).items(),
                                                                key=lambda kv: J.java_str_key(kv[0]))],
                "resourceProfiles": rps}

    # tasks
    def task_api(self, t, with_derived=True, logs_cache=None):
        ok = t["status"] == "SUCCESS"
        m = None
        if t["hasMetrics"]:
            vals = [v if ok else abs(v + 1) for v in t["m"]]

            def f(n):
                return vals[TM_INDEX[n]]
            m = {"executorDeserializeTime": f("executorDeserializeTime"),
                 "executorDeserializeCpuTime": f("executorDeserializeCpuTime"),
                 "executorRunTime": f("executorRunTime"), "executorCpuTime": f("executorCpuTime"),
                 "resultSize": f("resultSize"), "jvmGcTime": f("jvmGcTime"),
                 "resultSerializationTime": f("resultSerializationTime"),
                 "memoryBytesSpilled": f("memoryBytesSpilled"), "diskBytesSpilled": f("diskBytesSpilled"),
                 "peakExecutionMemory": f("peakExecutionMemory"),
                 "inputMetrics": {"bytesRead": f("inputBytesRead"), "recordsRead": f("inputRecordsRead")},
                 "outputMetrics": {"bytesWritten": f("outputBytesWritten"), "recordsWritten": f("outputRecordsWritten")},
                 "shuffleReadMetrics": {
                     "remoteBlocksFetched": f("shuffleRemoteBlocksFetched"),
                     "localBlocksFetched": f("shuffleLocalBlocksFetched"),
                     "fetchWaitTime": f("shuffleFetchWaitTime"), "remoteBytesRead": f("shuffleRemoteBytesRead"),
                     "remoteBytesReadToDisk": f("shuffleRemoteBytesReadToDisk"),
                     "localBytesRead": f("shuffleLocalBytesRead"), "recordsRead": f("shuffleRecordsRead"),
                     "remoteReqsDuration": f("shuffleRemoteReqsDuration"),
                     "shufflePushReadMetrics": {
                         "corruptMergedBlockChunks": f("shuffleCorruptMergedBlockChunks"),
                         "mergedFetchFallbackCount": f("shuffleMergedFetchFallbackCount"),
                         "remoteMergedBlocksFetched": f("shuffleMergedRemoteBlocksFetched"),
                         "localMergedBlocksFetched": f("shuffleMergedLocalBlocksFetched"),
                         "remoteMergedChunksFetched": f("shuffleMergedRemoteChunksFetched"),
                         "localMergedChunksFetched": f("shuffleMergedLocalChunksFetched"),
                         "remoteMergedBytesRead": f("shuffleMergedRemoteBytesRead"),
                         "localMergedBytesRead": f("shuffleMergedLocalBytesRead"),
                         "remoteMergedReqsDuration": f("shuffleMergedRemoteReqsDuration")}},
                 "shuffleWriteMetrics": {"bytesWritten": f("shuffleBytesWritten"), "writeTime": f("shuffleWriteTime"),
                                         "recordsWritten": f("shuffleRecordsWritten")}}
        fetch = t["resultFetchStart"]
        dur = t["duration"]
        eid = t["executorId"]
        if logs_cache is not None and eid in logs_cache:
            logs = logs_cache[eid]
        else:
            e = self.st.kind("executor").get(eid)
            logs = e["info"]["executorLogs"] if e is not None else {}
            if logs_cache is not None:
                logs_cache[eid] = logs
        launch = t["launchTime"]
        api_dur = dur if dur > 0 else None
        grt = self._getting_result(launch, fetch if fetch > 0 else -1, api_dur if api_dur is not None else -1)
        if t["status"] in ("FAILED", "KILLED", "SUCCESS") and m is not None and api_dur is not None:
            sd = max(0, api_dur - m["executorRunTime"] - m["executorDeserializeTime"]
                     - m["resultSerializationTime"] - grt)
        else:
            sd = 0
        return {"taskId": t["taskId"], "index": t["index"], "attempt": t["attempt"], "partitionId": t["partitionId"],
                "launchTime": J.date(launch), "resultFetchStart": J.date(fetch) if fetch > 0 else None,
                "duration": api_dur, "executorId": eid, "host": t["host"], "status": t["status"],
                "taskLocality": t["taskLocality"], "speculative": t["speculative"],
                "accumulatorUpdates": t["accumulatorUpdates"], "errorMessage": t["errorMessage"],
                "taskMetrics": m, "executorLogs": logs, "schedulerDelay": sd, "gettingResultTime": grt}

    def _getting_result(self, launch, fetch, duration):
        if fetch > 0:
            if duration > 0:
                return launch + duration - fetch
            return self.now - fetch
        return 0

    # Index values of TaskDataWrapper, as stored (negative for unsuccessful tasks).
    @staticmethod
    def _index_value(t, idx):
        m = t["m"]
        has = t["hasMetrics"]
        ok = t["status"] == "SUCCESS"

        def mv(n):
            return m[TM_INDEX[n]]

        def real(n):
            v = mv(n)
            return v if ok else abs(v + 1)
        if idx == "dur":
            return t["duration"]
        if idx == "ert":
            return mv("executorRunTime")
        if idx == "stby":
            return mv("shuffleLocalBytesRead") + mv("shuffleRemoteBytesRead") if has else -1
        if idx == "stbl":
            return mv("shuffleLocalBlocksFetched") + mv("shuffleRemoteBlocksFetched") if has else -1
        if idx == "dly":
            if not has:
                return -1
            fetch = t["resultFetchStart"]
            grt = View._grt_static(t["launchTime"], fetch, t["duration"])
            return max(0, t["duration"] - real("executorRunTime") - real("executorDeserializeTime")
                       - real("resultSerializationTime") - grt)
        if idx == "grt":
            if not has:
                return -1
            return View._grt_static(t["launchTime"], t["resultFetchStart"], t["duration"])
        return mv(idx)

    @staticmethod
    def _grt_static(launch, fetch, duration):
        if fetch > 0:
            if duration > 0:
                return launch + duration - fetch
            return int(time.time() * 1000) - fetch
        return 0

    def stage_tasks(self, key):
        return [t for t in self.st.kind("task").values() if t["stage"] == key]

    def task_list(self, key, offset, length, sort_index, ascending, statuses):
        ts = self.stage_tasks(key)
        if sort_index is None:
            ts.sort(key=lambda t: t["taskId"], reverse=not ascending)
        else:
            ts.sort(key=lambda t: (self._index_value(t, sort_index), t["taskId"]), reverse=not ascending)
        if statuses:
            ts = [t for t in ts if t["status"] in statuses][offset:offset + length]
        else:
            ts = ts[offset:offset + length]
        cache = {}
        return [self.task_api(t, logs_cache=cache) for t in ts]

    def exec_summaries(self, key):
        items = sorted([(k, v) for k, v in self.st.kind("exec_stage").items() if v["stage"] == key],
                       key=lambda kv: (kv[0][0], kv[0][1], J.java_str_key(kv[0][2])))
        return J.scala_map_items([(v["eid"], v["info"]) for k, v in items])

    def task_summary(self, key, quantiles):
        qs = sorted(quantiles)
        ts = self.stage_tasks(key)
        count = sum(1 for t in ts if self._index_value(t, "ert") >= 0)
        if count <= 0:
            return None
        idxs = [min(int(q * count), count - 1) for q in qs]

        def scan(index, fn):
            rows = sorted([t for t in ts if self._index_value(t, index) >= 0],
                          key=lambda t: (self._index_value(t, index), t["taskId"]))
            out = []
            for i in idxs:
                out.append(J.JDouble(fn(rows[i])) if i < len(rows) else J.JDouble(float("nan")))
            return out

        def F(n):
            return lambda t: t["m"][TM_INDEX[n]]

        def S(index, n):
            return scan(index, F(n))
        return {
            "quantiles": [J.JDouble(x) for x in qs],
            "duration": scan("dur", lambda t: t["duration"]),
            "executorDeserializeTime": S("executorDeserializeTime", "executorDeserializeTime"),
            "executorDeserializeCpuTime": S("executorDeserializeCpuTime", "executorDeserializeCpuTime"),
            "executorRunTime": S("ert", "executorRunTime"),
            "executorCpuTime": S("executorCpuTime", "executorCpuTime"),
            "resultSize": S("resultSize", "resultSize"),
            "jvmGcTime": S("jvmGcTime", "jvmGcTime"),
            "resultSerializationTime": S("resultSerializationTime", "resultSerializationTime"),
            "gettingResultTime": scan("grt", lambda t: self._index_value(t, "grt")),
            "schedulerDelay": scan("dly", lambda t: self._index_value(t, "dly")),
            "peakExecutionMemory": S("peakExecutionMemory", "peakExecutionMemory"),
            "memoryBytesSpilled": S("memoryBytesSpilled", "memoryBytesSpilled"),
            "diskBytesSpilled": S("diskBytesSpilled", "diskBytesSpilled"),
            "inputMetrics": {"bytesRead": S("inputBytesRead", "inputBytesRead"),
                             "recordsRead": S("inputRecordsRead", "inputRecordsRead")},
            "outputMetrics": {"bytesWritten": S("outputBytesWritten", "outputBytesWritten"),
                              "recordsWritten": S("outputRecordsWritten", "outputRecordsWritten")},
            "shuffleReadMetrics": {
                "readBytes": scan("stby", lambda t: t["m"][TM_INDEX["shuffleLocalBytesRead"]]
                                  + t["m"][TM_INDEX["shuffleRemoteBytesRead"]]),
                "readRecords": S("shuffleRecordsRead", "shuffleRecordsRead"),
                "remoteBlocksFetched": S("shuffleRemoteBlocksFetched", "shuffleRemoteBlocksFetched"),
                "localBlocksFetched": S("shuffleLocalBlocksFetched", "shuffleLocalBlocksFetched"),
                "fetchWaitTime": S("shuffleFetchWaitTime", "shuffleFetchWaitTime"),
                "remoteBytesRead": S("shuffleRemoteBytesRead", "shuffleRemoteBytesRead"),
                "remoteBytesReadToDisk": S("shuffleRemoteBytesReadToDisk", "shuffleRemoteBytesReadToDisk"),
                "totalBlocksFetched": scan("stbl", lambda t: t["m"][TM_INDEX["shuffleLocalBlocksFetched"]]
                                           + t["m"][TM_INDEX["shuffleRemoteBlocksFetched"]]),
                "remoteReqsDuration": S("shuffleRemoteReqsDuration", "shuffleRemoteReqsDuration"),
                "shufflePushReadMetricsDist": {
                    "corruptMergedBlockChunks": S("shuffleCorruptMergedBlockChunks", "shuffleCorruptMergedBlockChunks"),
                    "mergedFetchFallbackCount": S("shuffleMergedFetchFallbackCount", "shuffleMergedFetchFallbackCount"),
                    "remoteMergedBlocksFetched": S("shuffleMergedRemoteBlocksFetched", "shuffleMergedRemoteBlocksFetched"),
                    "localMergedBlocksFetched": S("shuffleMergedLocalBlocksFetched", "shuffleMergedLocalBlocksFetched"),
                    "remoteMergedChunksFetched": S("shuffleMergedRemoteChunksFetched", "shuffleMergedRemoteChunksFetched"),
                    "localMergedChunksFetched": S("shuffleMergedLocalChunksFetched", "shuffleMergedLocalChunksFetched"),
                    "remoteMergedBytesRead": S("shuffleMergedRemoteBytesRead", "shuffleMergedRemoteBytesRead"),
                    "localMergedBytesRead": S("shuffleMergedLocalBytesRead", "shuffleMergedLocalBytesRead"),
                    "remoteMergedReqsDuration": S("shuffleMergedRemoteReqsDuration", "shuffleMergedRemoteReqsDuration")}},
            "shuffleWriteMetrics": {"writeBytes": S("shuffleBytesWritten", "shuffleBytesWritten"),
                                    "writeRecords": S("shuffleRecordsWritten", "shuffleRecordsWritten"),
                                    "writeTime": S("shuffleWriteTime", "shuffleWriteTime")},
        }

    def exec_distributions(self, key, quantiles):
        qs = sorted(quantiles)
        summ = self.exec_summaries(key)
        if not summ:
            return None
        vals = [v for _, v in summ]

        def qv(sorted_vals):
            n = len(sorted_vals)
            if n == 0:
                return [J.JDouble(0.0) for _ in qs]
            return [J.JDouble(sorted_vals[min(int(q * n), n - 1)]) for q in qs]

        def D(field):
            return qv(sorted(float(v[field]) for v in vals))
        peaks = [v["peakMemoryMetrics"] for v in vals if v["peakMemoryMetrics"] is not None]
        return {"quantiles": [J.JDouble(x) for x in qs], "taskTime": D("taskTime"), "failedTasks": D("failedTasks"),
                "succeededTasks": D("succeededTasks"), "killedTasks": D("killedTasks"),
                "inputBytes": D("inputBytes"), "inputRecords": D("inputRecords"), "outputBytes": D("outputBytes"),
                "outputRecords": D("outputRecords"), "shuffleRead": D("shuffleRead"),
                "shuffleReadRecords": D("shuffleReadRecords"), "shuffleWrite": D("shuffleWrite"),
                "shuffleWriteRecords": D("shuffleWriteRecords"), "memoryBytesSpilled": D("memoryBytesSpilled"),
                "diskBytesSpilled": D("diskBytesSpilled"),
                "peakMemoryMetrics": {n: qv(sorted(float(p.get(n)) for p in peaks)) for n in R.METRIC_NAMES}}

    def new_stage_data(self, s, details, task_status, with_summaries, quantiles):
        info = s["info"]
        if not details and not with_summaries:
            return info
        key = (info["stageId"], info["attemptId"])
        d = dict(info)
        if details:
            tasks = self.task_list(key, 0, INT_MAX, None, False, task_status)
            d["tasks"] = {str(k): v for k, v in J.scala_map_items([(t["taskId"], t) for t in tasks])}
            d["executorSummary"] = dict(self.exec_summaries(key))
            sp = self.st.kind("spec").get(key)
            d["speculationSummary"] = sp
        if with_summaries:
            d["taskMetricsDistributions"] = self.task_summary(key, quantiles)
            d["executorMetricsDistributions"] = self.exec_distributions(key, quantiles)
        return d

    def stages(self, rest, q):
        task_status = [_enum(x, ["RUNNING", "KILLED", "FAILED", "SUCCESS", "UNKNOWN"]) for x in q.get("taskStatus", [])]
        with_sum = _bool(q, "withSummaries", False)
        if not rest:
            statuses = [_enum(x, ["ACTIVE", "COMPLETE", "FAILED", "PENDING", "SKIPPED"]) for x in q.get("status", [])]
            details = _bool(q, "details", False)
            quant = _quantiles(q, "quantiles", "0.0,0.25,0.5,0.75,1.0")
            keys = sorted(self.st.kind("stage"), reverse=True)
            ss = [self.st.kind("stage")[k] for k in keys]
            ss = [s for s in ss if not statuses or s["info"]["status"] in statuses]
            out = [self.new_stage_data(s, details, task_status, with_sum, quant) for s in ss]
            if details and task_status:
                def keep(s):
                    for ts in task_status:
                        if ts == "FAILED" and s["numFailedTasks"] > 0:
                            return True
                        if ts == "KILLED" and s["numKilledTasks"] > 0:
                            return True
                        if ts == "RUNNING" and s["numActiveTasks"] > 0:
                            return True
                        if ts == "SUCCESS" and s["numCompleteTasks"] > 0:
                            return True
                        if ts == "UNKNOWN" and (s["numTasks"] - s["numFailedTasks"] - s["numKilledTasks"]
                                                - s["numActiveTasks"] - s["numCompleteTasks"]) > 0:
                            return True
                    return False
                out = [s for s in out if keep(s)]
            return out
        if not re.fullmatch(r"\d+", rest[0]):
            raise JERSEY_404
        sid = _int(rest[0])
        if len(rest) == 1:
            details = _bool(q, "details", True)
            quant = _quantiles(q, "quantiles", "0.0,0.25,0.5,0.75,1.0")
            keys = sorted(k for k in self.st.kind("stage") if k[0] == sid)
            ret = [self.new_stage_data(self.st.kind("stage")[k], details, task_status, with_sum, quant) for k in keys]
            if not ret:
                raise not_found("unknown stage: %d" % sid)
            return ret
        if not re.fullmatch(r"\d+", rest[1]):
            raise JERSEY_404
        att = _int(rest[1])
        key = (sid, att)
        if len(rest) == 2:
            details = _bool(q, "details", True)
            quant = _quantiles(q, "quantiles", "0.0,0.25,0.5,0.75,1.0")
            s = self.st.kind("stage").get(key)
            if s is None:
                ids = [k[1] for k in sorted(self.st.kind("stage")) if k[0] == sid]
                if ids:
                    raise not_found("unknown attempt for stage %d.  Found attempts: [%s]"
                                    % (sid, ",".join(map(str, ids))))
                raise not_found("unknown stage: %d" % sid)
            return self.new_stage_data(s, details, task_status, with_sum, quant)
        if len(rest) == 3 and rest[2] == "taskSummary":
            quant = _quantiles(q, "quantiles", "0.05,0.25,0.5,0.75,0.95")
            r = self.task_summary(key, quant)
            if r is None:
                raise not_found("No tasks reported metrics for %d / %d yet." % key)
            return r
        if len(rest) == 3 and rest[2] == "taskList":
            offset = _int(q["offset"][0]) if "offset" in q else 0
            length = _int(q["length"][0]) if "length" in q else 20
            sort = q["sortBy"][0] if "sortBy" in q else "ID"
            sort = _enum(sort, ["ID", "INCREASING_RUNTIME", "DECREASING_RUNTIME"],
                         {"runtime": "INCREASING_RUNTIME", "-runtime": "DECREASING_RUNTIME"})
            statuses = [_enum(x, ["RUNNING", "KILLED", "FAILED", "SUCCESS", "UNKNOWN"]) for x in q.get("status", [])]
            idx = {"ID": None, "INCREASING_RUNTIME": "ert", "DECREASING_RUNTIME": "ert"}[sort]
            return self.task_list(key, offset, length, idx, sort != "DECREASING_RUNTIME", statuses)
        raise JERSEY_404

    def sql(self, rest, q):
        details = _bool(q, "details", True)
        plan = _bool(q, "planDescription", True)
        execs = self.st.kind("sql")
        if not rest:
            offset = _int(q["offset"][0]) if "offset" in q else 0
            length = _int(q["length"][0]) if "length" in q else 20
            keys = sorted(execs)[max(offset, 0):]
            keys = keys[:max(length, 0)] if length < len(keys) else keys
            return [Q.execution_data(execs[k], self.st.kind("sqlgraph")[k], details, plan, self.now) for k in keys]
        if len(rest) == 1 and re.fullmatch(r"\d+", rest[0]):
            eid = int(rest[0])
            if eid not in execs:
                raise not_found("unknown query execution id: %d" % eid)
            return Q.execution_data(execs[eid], self.st.kind("sqlgraph")[eid], details, plan, self.now)
        raise JERSEY_404


# ---------------------------------------------------------------- serve

def serve(paths, port):
    import http.server

    servers = [Server(p) for p in paths]

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            target = self.path
            if not target.startswith("/api/v1"):
                st, ct, body = 404, "text/plain", b"Only /api/v1 is served."
            else:
                st, ct, body = 404, "text/plain", b"no such app"
                for s in servers:
                    st, ct, body = s.get(target)
                    if st != 404 or "/applications/" not in target:
                        break
                if target.split("?")[0].rstrip("/") == "/api/v1/applications":
                    merged = []
                    for s in servers:
                        merged.extend(s.app_list(urllib.parse.parse_qs(urllib.parse.urlsplit(target).query)))
                    st, ct, body = 200, "application/json", J.dumps(merged).encode()
            self.send_response(st)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    sys.stderr.write("serving %d log path(s) on http://127.0.0.1:%d/api/v1 (Ctrl-C to stop)\n" % (len(paths), port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main_api(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: bloodpipe api PATH ENDPOINT   (for example: api events.log /applications)\n")
        return 2
    path, endpoint = argv
    if not os.path.exists(path):
        sys.stderr.write("error: %s does not exist\n" % path)
        return 3
    if not endpoint.startswith("/"):
        endpoint = "/" + endpoint
    s = Server(path)
    if s.single and s.unlisted and not s.apps:
        sys.stderr.write("error: the Spark History Server cannot load %s: %s. No answer is given.\n"
                         % s.unlisted[0])
        return 3
    if s.single or os.environ.get("BLOODPIPE_API_VERBOSE"):
        for n in s.notes:
            sys.stderr.write("note: %s\n" % n)
    st, ct, body = s.get(endpoint)
    sys.stdout.buffer.write(body)
    if ct != "application/octet-stream":
        sys.stdout.write("\n")
    return 0 if st == 200 else 1


def main_serve(argv):
    port = 18080
    paths = []
    i = 0
    while i < len(argv):
        if argv[i] == "--port":
            port = int(argv[i + 1])
            i += 2
        else:
            paths.append(argv[i])
            i += 1
    if not paths:
        sys.stderr.write("usage: bloodpipe serve PATH... [--port N]\n")
        return 2
    return serve(paths, port)
