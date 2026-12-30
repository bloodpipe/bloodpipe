"""Contract projection only: stand in for `bloodpipe analyse|diff ... --json`.

Calls OR1's reference reducer (oracle/reduce.py) and, for diff, assembles the
brief's section 6 diff envelope from the reducer's own parts: the baseline and
candidate analysis results with five stage rows each, plus comparability,
reasons and deltas. Plain files only. Its timings say nothing about Bloodpipe.
"""

import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "oracle"))
import reduce as R  # noqa: E402


def main(argv):
    args = [a for a in argv if a != "--json"]
    if args and args[0] == "analyse":
        top = int(args[args.index("--top") + 1]) if "--top" in args else 5
        doc = R.analyse(args[1], top)
        print(R.dumps(doc))
        return {"complete": 0, "partial": 4}.get(doc["status"], 3)
    if args and args[0] == "diff":
        b, c = R.analyse(args[1]), R.analyse(args[2])
        d = R.diff(b, c)
        result = None
        if b.get("result") and c.get("result"):
            result = {"baseline": b["result"], "candidate": c["result"], **{k: v for k, v in d.items() if k != "status"}}
        doc = {"schema_version": R.SCHEMA_VERSION, "tool_version": R.TOOL_VERSION, "command": "diff",
               "status": d["status"], "result": result,
               "warnings": b.get("warnings", []) + c.get("warnings", []), "warnings_omitted": 0, "error": None}
        print(json.dumps(doc, separators=(",", ":")))
        return {"complete": 0, "inconclusive": 4}.get(d["status"], 3)
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
