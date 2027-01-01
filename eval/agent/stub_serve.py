#!/usr/bin/env python3
"""A stub Bloodpipe with `api` and `serve` for eval/agent/check_helper_tests.py (slice 004 T041). Never measured.

Usage: stub_serve.py MODE api LOG PATH | stub_serve.py MODE serve --port N -- LOG...
Modes: ok; onebyte (serve adds one byte to one body); status (serve answers 404 where api answers).
A log is a text file whose first line is its application ID.
"""

import http.server
import socketserver
import json
import sys
import urllib.parse



class LoopbackServer(http.server.ThreadingHTTPServer):
    """Skips HTTPServer.server_bind's reverse DNS lookup of the host's name, which can stall on a CI runner."""

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

def app_of(log):
    return open(log).readline().strip()


def answer(apps, path):
    """(status, body) for path over the logs' application IDs."""
    p = urllib.parse.urlsplit(path).path
    if p == "/version":
        return 200, json.dumps({"spark": "4.1.4"})
    if p == "/applications":
        return 200, json.dumps([{"id": a, "attempts": [{"completed": True}]} for a in apps])
    parts = p.strip("/").split("/")
    if len(parts) >= 2 and parts[1] in apps and "987654" not in p and "no-such" not in p:
        if parts[-1] in ("jobs", "stages", "rdd", "sql"):
            return 200, "[]"
        return 200, json.dumps({"path": path})
    return 404, json.dumps({"error": "not found"})


def main(argv):
    mode, cmd = argv[0], argv[1]
    if cmd == "api":
        log, path = argv[2], argv[3]
        status, body = answer([app_of(log)], path)
        sys.stdout.write(body + "\n")
        return 0 if status == 200 else 2
    port = int(argv[argv.index("--port") + 1])
    logs = argv[argv.index("--") + 1:]
    apps = [app_of(l) for l in logs]
    sys.stderr.write("bloodpipe: serving http://127.0.0.1:%d/api/v1\n" % port)
    sys.stderr.flush()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = self.path[len("/api/v1"):]
            status, body = answer(apps, path)
            if mode == "onebyte" and path.endswith("/environment"):
                body += " "
            if mode == "status" and path.endswith("/executors"):
                status = 404
            b = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    LoopbackServer(("127.0.0.1", port), H).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
