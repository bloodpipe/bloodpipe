#!/usr/bin/env python3
"""Measure and grade the U0 agent runs from opencode's session store (read only).

Usage: measure.py WORKDIR PARENT_SESSION_ID [TITLE_PREFIX]
Finds child sessions of PARENT_SESSION_ID whose title is a run ID from
WORKDIR/plan.json, then writes WORKDIR/agent-results.json. Per run: the final
answer, correctness (eval/run.py's grade()), tool calls, turns (assistant
messages), bytes of tool output returned to the agent, estimated tokens
(bytes / 4), billed input tokens (input + cache read + cache write, summed over
assistant messages), wall time, and every command, for the reviewer.
"""

import json
import math
import os
import re
import sqlite3
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "eval"))
from run import grade  # noqa: E402

DB = os.path.expanduser("~/.local/share/opencode/opencode.db")


def normalise(v):
    """Numeric strings to ints, applied to every arm alike (type slips are not content errors)."""
    if isinstance(v, str) and re.fullmatch(r"-?[0-9]+", v.strip()):
        return int(v)
    if isinstance(v, str) and v.strip().startswith("["):
        try:
            return normalise(json.loads(v))
        except ValueError:
            inner = v.strip()[1:-1] if v.strip().endswith("]") else None
            if inner is None:
                return v
            return [normalise(x.strip().strip("'\"")) for x in inner.split(",") if x.strip()]
    if isinstance(v, str) and v.strip() in ("true", "false"):
        return v.strip() == "true"
    if isinstance(v, list):
        return [normalise(x) for x in v]
    if isinstance(v, dict):
        return {k: normalise(x) for k, x in v.items()}
    return v


def final_answer(text):
    for line in reversed(text.strip().split("\n")):
        line = line.strip().strip("`").strip()
        if line.startswith("{") and '"answer"' in line:
            try:
                return json.loads(line).get("answer"), True
            except ValueError:
                return None, False
    m = re.findall(r'\{"answer".*\}', text)
    if m:
        try:
            return json.loads(m[-1]).get("answer"), True
        except ValueError:
            pass
    return None, False


def main(work, parent, prefix=""):
    plan = {p["run_id"]: p for p in json.load(open(os.path.join(work, "plan.json")))["plan"]}
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    rows = con.execute("select id, title, time_created from session_v2 where parent_id=?", (parent,)).fetchall()
    out = {}
    for sid, title, created in rows:
        rid = (title or "").strip()
        if prefix:
            if not rid.startswith(prefix):
                continue
            rid = rid[len(prefix):]
        elif rid.startswith("R2-"):
            continue
        if rid not in plan:
            continue
        msgs = con.execute("select id, type, data from session_message where session_id=? order by seq", (sid,)).fetchall()
        parts = con.execute("select message_id, ordinal, type, data from session_part where session_id=? order by time_created, ordinal", (sid,)).fetchall()
        turns, billed, t_end = 0, 0, None
        last_assistant = None
        for mid, typ, data in msgs:
            if typ != "assistant":
                continue
            d = json.loads(data)
            turns += 1
            tok = d.get("tokens") or {}
            cache = tok.get("cache") or {}
            billed += (tok.get("input") or 0) + (cache.get("read") or 0) + (cache.get("write") or 0)
            t_end = (d.get("time") or {}).get("completed") or t_end
            last_assistant = mid
        calls, out_bytes, cmds, tools_used = 0, 0, [], set()
        final_text = ""
        for mid, ordinal, typ, data in parts:
            d = json.loads(data)
            if typ == "tool":
                calls += 1
                tools_used.add(d.get("name"))
                st = d.get("state") or {}
                body = "".join(c.get("text", "") for c in (st.get("content") or []) if isinstance(c, dict))
                if not body and isinstance(st.get("output"), str):
                    body = st["output"]
                b = len(body.encode("utf-8"))
                out_bytes += b
                cmds.append({"tool": d.get("name"), "input": st.get("input"), "output_bytes": b})
            elif typ == "text" and mid == last_assistant:
                final_text += d.get("text", "")
        if not final_text:
            for mid, ordinal, typ, data in reversed(parts):
                if typ == "text":
                    final_text = json.loads(data).get("text", "")
                    break
        p = plan[rid]
        answer, parsed = final_answer(final_text)
        ok, fields = grade(p["expected"], normalise(answer)) if parsed else (False, {})
        strict_ok = grade(p["expected"], answer)[0] if parsed else False
        if parsed and answer == "unanswerable":
            ok = p["expected"] == {"hot_key_determinable": False}
        if calls > 20:
            ok = False
        out[rid] = {
            "session": sid, "task": p["task"], "tool": p["tool"], "rep": p["rep"], "instance": p["instance"],
            "core": p["core"], "answer": answer, "parsed": parsed, "correct": ok, "correct_strict_types": strict_ok and ok, "fields": fields,
            "tool_calls": calls, "turns": turns, "tool_output_bytes": out_bytes,
            "est_tokens": math.ceil(out_bytes / 4), "billed_input_tokens": billed,
            "wall_ms": (t_end - created) if t_end else None, "tools_used": sorted(t for t in tools_used if t),
            "commands": cmds, "final_text": final_text[-1500:],
        }
    path = os.path.join(work, "agent-results%s.json" % ("-" + prefix.strip("-").lower() if prefix else ""))
    prev = json.load(open(path)) if os.path.exists(path) else {}
    prev.update(out)
    json.dump(prev, open(path, "w"), indent=1, sort_keys=True)
    done = sorted(prev)
    print("%d runs measured (%d new); missing: %s" % (len(done), len(out),
          ", ".join(sorted(set(plan) - set(done) - ({k for k in plan if not k.endswith("-proto")} if prefix else set()))) or "none"))
    for rid in sorted(out):
        r = out[rid]
        print("%-16s %-5s calls %2d turns %2d bytes %7d billed %7d %s" % (
            rid, "ok" if r["correct"] else "WRONG", r["tool_calls"], r["turns"], r["tool_output_bytes"],
            r["billed_input_tokens"], json.dumps(r["answer"])[:120]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
