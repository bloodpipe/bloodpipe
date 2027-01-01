#!/usr/bin/env python3
"""A stub History Server for the harness's self-tests (slice 004 T011, T040, T041).

Reads its port and log directory from $SPARK_CONF_DIR/spark-defaults.conf as
the real History Server does, binds 127.0.0.1 and answers Q01 to Q10 from a
generator `expected.json`, so bench/run.py's validation applies unchanged.
Never used for a measurement.

Usage (as the command in a test lock):
    python3 -I bench/stub_shs.py --expected PATH [--mode MODE]

Modes: ok, slow (lists the application after 1.5 s), http500 (Q04 answers
500), early-exit (prints an OutOfMemoryError with private-looking values and
exits 3 before serving), nonloopback (binds every address), wrong (one job's
status is wrong), oom-memory (early-exit unless spark.history.store.path is
set, so the disk configuration succeeds), nonloopback-later (loopback on its
first start for a given expected.json, every address after).
"""

import getpass
import http.server
import json
import os
import socket
import socketserver
import sys
import time
import urllib.parse


def conf():
    out = {}
    path = os.path.join(os.environ.get("SPARK_CONF_DIR", ""), "spark-defaults.conf")
    for line in open(path):
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and not parts[0].startswith("#"):
            out[parts[0]] = parts[1]
    return out


def bodies(exp, mode):
    app = exp["app_id"]
    la = exp["largest_stage_attempt"]
    jobs = [{"jobId": j["job_id"], "status": j["status"]} for j in exp["jobs"]]
    if mode == "wrong" and jobs:
        jobs[0]["status"] = "UNKNOWN"
    stages = []
    for s in exp["stages"]:
        stages.append({"stageId": s["stage_id"], "attemptId": s["attempt_id"], "status": s["status"],
                       "numTasks": s["num_tasks"], "numCompleteTasks": s["complete"], "numFailedTasks": s["failed"],
                       "numKilledTasks": s["killed"], "executorRunTime": s["executor_run_ms"],
                       "shuffleWriteBytes": s["shuffle_write_bytes"], "shuffleReadBytes": s["shuffle_read_bytes"],
                       "memoryBytesSpilled": s["memory_spill_bytes"], "diskBytesSpilled": s["disk_spill_bytes"]})
    big = [s for s in exp["stages"] if (s["stage_id"], s["attempt_id"]) == (la["stage_id"], la["attempt_id"])][0]
    n5 = min(5, big["terminal_attempts"])
    base = "/api/v1/applications/%s" % app
    return {
        "/api/v1/applications": [{"id": app, "name": "stub", "attempts": [
            {"completed": True, "lastUpdated": "2027-01-01T00:00:00.000GMT", "lastUpdatedEpoch": int(time.time() * 1000)}]}],
        base: {"id": app, "name": "stub", "attempts": [{"completed": True}]},
        base + "/jobs": jobs,
        base + "/stages": stages,
        base + "/allexecutors": [{"id": str(i)} for i in range(exp["executors"])],
        base + "/environment": {"sparkProperties": []},
        base + "/stages/%d/%d" % (la["stage_id"], la["attempt_id"]): {"stageId": la["stage_id"], "attemptId": la["attempt_id"]},
        base + "/stages/%d/%d/taskSummary" % (la["stage_id"], la["attempt_id"]): {"quantiles": [0.5]},
        base + "/stages/%d/%d/taskList" % (la["stage_id"], la["attempt_id"]): [{"taskId": i, "duration": 1000 - i}
                                                                            for i in range(n5)],
        base + "/sql": [{"id": i} for i in range(exp["sql_executions"])],
    }


class LoopbackServer(http.server.ThreadingHTTPServer):
    """HTTPServer.server_bind also looks up the host's fully qualified name, a reverse DNS query that
    can stall for longer than the harness's 30 s listing timeout on a CI runner; the stub needs no name."""

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def main(argv):
    exp_path, mode = None, "ok"
    i = 0
    while i < len(argv):
        if argv[i] == "--expected":
            exp_path = argv[i + 1]
            i += 1
        elif argv[i] == "--mode":
            mode = argv[i + 1]
            i += 1
        i += 1
    c = conf()
    if mode == "oom-memory":
        mode = "ok" if c.get("spark.history.store.path") else "early-exit"
    if mode == "nonloopback-later":
        count = exp_path + ".starts"
        n = int(open(count).read()) if os.path.exists(count) else 0
        open(count, "w").write(str(n + 1))
        mode = "ok" if n == 0 else "nonloopback"
    if mode == "early-exit":
        sys.stderr.write("INFO starting as %s on %s in %s\n" % (getpass.getuser(), socket.gethostname(),
                                                               os.path.expanduser("~")))
        sys.stderr.write("java.lang.OutOfMemoryError: Java heap space\n")
        sys.stderr.flush()
        return 3
    exp = json.load(open(exp_path))
    answers = bodies(exp, mode)
    port = int(c["spark.history.ui.port"])
    host = "0.0.0.0" if mode == "nonloopback" else "127.0.0.1"
    started = time.monotonic()
    ballast = bytearray(24 * 2**20)  # a measurable resident size
    for k in range(0, len(ballast), 4096):
        ballast[k] = 1

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if path == "/api/v1/applications" and mode == "slow" and time.monotonic() - started < 1.5:
                body, status = b"[]", 200
            elif mode == "http500" and path.endswith("/stages") and path.count("/") == 5:
                body, status = b'{"error": "boom"}', 500
            elif path in answers:
                body, status = json.dumps(answers[path]).encode(), 200
            else:
                body, status = b'{"error": "not found"}', 404
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = LoopbackServer((host, port), H)
    sys.stderr.write("INFO HistoryServer: bound to %s:%d as %s\n" % (host, port, getpass.getuser()))
    sys.stderr.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
