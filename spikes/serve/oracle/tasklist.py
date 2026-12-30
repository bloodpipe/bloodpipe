"""Independent writer of the spike's synthetic taskList body (not Blood).

Usage: python3 -I tasklist.py COUNT   prints the SHA-256 and byte length.

The text follows Jackson's default pretty printer as the History Server uses
it: "[ {" ... "}, {" ... "} ]", two-space indents, " : " separators, "[ ]" for
an empty list. Written from that format, not from the Blood code.
"""

import hashlib
import sys


def task(i):
    return (
        '{\n'
        '  "taskId" : %d,\n'
        '  "index" : %d,\n'
        '  "attempt" : 0,\n'
        '  "partitionId" : %d,\n'
        '  "launchTime" : "2026-12-29T18:34:42.723GMT",\n'
        '  "duration" : %d,\n'
        '  "executorId" : "driver",\n'
        '  "host" : "spark-fixture",\n'
        '  "status" : "SUCCESS",\n'
        '  "taskLocality" : "PROCESS_LOCAL",\n'
        '  "speculative" : false,\n'
        '  "accumulatorUpdates" : [ ],\n'
        '  "taskMetrics" : {\n'
        '    "executorRunTime" : %d,\n'
        '    "resultSize" : 1700\n'
        '  }\n'
        '}'
    ) % (i, i, i, i * 7919 % 1000, i * 31 % 977)


def body_digest(count):
    h = hashlib.sha256()
    n = 0
    if count == 0:
        b = b"[ ]"
        h.update(b)
        return h.hexdigest(), len(b)
    for i in range(count):
        b = (("[ " if i == 0 else ", ") + task(i)).encode()
        h.update(b)
        n += len(b)
    h.update(b" ]")
    return h.hexdigest(), n + 2


if __name__ == "__main__":
    d, n = body_digest(int(sys.argv[1]))
    print(d, n)
