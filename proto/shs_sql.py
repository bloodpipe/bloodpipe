"""Port of Spark 4.1.4's SQLAppStatusListener, SparkPlanGraph and MetricUtils for /sql."""

from decimal import Decimal, ROUND_HALF_UP
import struct

import shs_jackson as J

UNKNOWN_INDEX = -1
MAX_RETAINED_EXECUTIONS = 1000


# ---------------------------------------------------------------- formatting

def _java_fixed(x, places):
    """Java's %.Nf: half-up rounding of the shortest decimal form of the double."""
    d = Decimal(repr(float(x)))
    q = d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    s = format(q, "f")
    return s


def _f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def _group(n):
    s = "{:,}".format(abs(n))
    return ("-" if n < 0 else "") + s


SI = [(1 << 60, "EiB"), (1 << 50, "PiB"), (1 << 40, "TiB"), (1 << 30, "GiB"), (1 << 20, "MiB"),
      (1 << 10, "KiB"), (1, "B")]


def bytes_to_string(size):
    i = 0
    while i < len(SI) - 1 and size < 2 * SI[i][0]:
        i += 1
    return "%s %s" % (_java_fixed(size / SI[i][0], 1), SI[i][1])


def ms_to_string(ms):
    if ms < 1000:
        return "%d ms" % ms
    if ms < 60000:
        return "%s s" % _java_fixed(_f32(_f32(ms) / 1000), 1)
    if ms < 3600000:
        return "%s m" % _java_fixed(_f32(_f32(ms) / 60000), 1)
    return "%s h" % _java_fixed(_f32(_f32(ms) / 3600000), 2)


def _avg_format(v):
    # NumberFormat.getNumberInstance(Locale.US): at most 3 fraction digits, HALF_EVEN, grouping.
    x = Decimal(repr(v / 10.0)).quantize(Decimal("0.001"), rounding="ROUND_HALF_EVEN")
    s = format(x, "f").rstrip("0").rstrip(".")
    ip, _, fp = s.partition(".")
    neg = ip.startswith("-")
    ip = "{:,}".format(int(ip.lstrip("-") or "0"))
    return ("-" if neg else "") + ip + ("." + fp if fp else "")


SUFFIX = "(min, med, max (stageId: taskId))"


def string_value(mtype, values, max_metrics):
    task_info = "(driver)" if not max_metrics else "(stage %d.%d: task %d)" % (
        max_metrics[1], max_metrics[2], max_metrics[3])
    if mtype == "sum":
        return _group(sum(values))
    if mtype == "average":
        valid = sorted(v for v in values if v > 0)
        if len(valid) <= 1:
            return _avg_format(valid[0] if valid else 0)
        mn, med, mx = (_avg_format(valid[0]), _avg_format(valid[len(valid) // 2]), _avg_format(valid[-1]))
        return "%s:\n(%s, %s, %s %s)" % (SUFFIX, mn, med, mx, task_info)
    if mtype == "size":
        fmt = bytes_to_string
    elif mtype == "timing":
        fmt = ms_to_string
    elif mtype == "nsTiming":
        def fmt(ns):
            return ms_to_string(int(ns / 1000000) if ns >= 0 else -((-ns) // 1000000))
    else:
        raise ValueError("unexpected metrics type: %s" % mtype)
    valid = sorted(v for v in values if v >= 0)
    if len(valid) <= 1:
        return fmt(valid[0] if valid else 0)
    return "total %s\n%s (%s, %s, %s %s)" % (SUFFIX, fmt(sum(valid)), fmt(valid[0]),
                                            fmt(valid[len(valid) // 2]), fmt(valid[-1]), task_info)


def metric_needs_max(mtype):
    return mtype != "sum"


# ---------------------------------------------------------------- plan graph

class Node:
    def __init__(self, nid, name, desc, metrics, cluster=False):
        self.id, self.name, self.desc, self.metrics = nid, name, desc, metrics
        self.cluster = cluster
        self.nodes = []


def _plan_key(p):
    # SparkPlanInfo equality: nodeName, simpleString and children (recursively).
    return (p.get("nodeName"), p.get("simpleString"), tuple(_plan_key(c) for c in p.get("children", [])))


def _metrics(p):
    return [(m.get("name"), int(m.get("accumulatorId")), m.get("metricType")) for m in p.get("metrics", [])]


def build_graph(plan):
    counter = [0]
    nodes, edges, exchanges = [], [], {}

    def nid():
        counter[0] += 1
        return counter[0] - 1

    def build(p, parent, subgraph):
        name = p.get("nodeName", "")
        children = p.get("children", [])
        if name.startswith("WholeStageCodegen"):
            cl = Node(nid(), name, p.get("simpleString"), _metrics(p), cluster=True)
            nodes.append(cl)
            build(children[0], parent, cl)
        elif name == "InputAdapter":
            build(children[0], parent, None)
        elif name in ("BroadcastQueryStage", "ShuffleQueryStage"):
            k = _plan_key(children[0])
            if k in exchanges:
                edges.append((exchanges[k].id, parent.id))
            else:
                build(children[0], parent, None)
        elif name in ("TableCacheQueryStage", "ResultQueryStage"):
            build(children[0], parent, None)
        elif name == "Subquery" and subgraph is not None:
            build(p, parent, None)
        elif name == "Subquery" and _plan_key(p) in exchanges:
            e = (exchanges[_plan_key(p)].id, parent.id)
            if e not in edges:
                edges.append(e)
        elif name == "ReusedSubquery":
            build(children[0], parent, subgraph)
        elif name == "ReusedExchange" and _plan_key(children[0]) in exchanges:
            edges.append((exchanges[_plan_key(children[0])].id, parent.id))
        else:
            node = Node(nid(), name, p.get("simpleString"), _metrics(p))
            if subgraph is None:
                nodes.append(node)
            else:
                subgraph.nodes.append(node)
            if "Exchange" in name or name == "Subquery":
                exchanges[_plan_key(p)] = node
            if parent is not None:
                edges.append((node.id, parent.id))
            for c in children:
                build(c, node, subgraph)

    build(plan, None, None)
    all_nodes = []
    for n in nodes:
        if n.cluster:
            all_nodes.extend(n.nodes)
            all_nodes.append(n)
        else:
            all_nodes.append(n)
    return {"all": all_nodes, "edges": edges}


# ---------------------------------------------------------------- listener

class LiveStageMetrics:
    def __init__(self, sid, att, num_tasks, types):
        self.sid, self.att, self.num_tasks, self.types = sid, att, num_tasks, types
        self.task_indices = {}
        self.completed = set()
        self.task_metrics = {}
        self.max_task = {}

    def register(self, tid, idx):
        self.task_indices[tid] = idx

    def update(self, tid, eidx, finished, ups):
        if eidx == UNKNOWN_INDEX:
            if tid not in self.task_indices:
                return
            idx = self.task_indices[tid]
        else:
            self.register(tid, eidx)
            idx = eidx
        if idx in self.completed:
            return
        for a in ups:
            if a.update is None or a.id not in self.types:
                continue
            u = a.update
            value = int(u) if isinstance(u, str) else u
            arr = self.task_metrics.setdefault(a.id, [0] * self.num_tasks)
            arr[idx] = value
            if metric_needs_max(self.types[a.id]):
                mt = self.max_task.setdefault(a.id, [value, tid])
                if value > mt[0]:
                    mt[0], mt[1] = value, tid
        if finished:
            self.completed.add(idx)


class LiveExecution:
    def __init__(self, eid):
        self.eid = eid
        self.root = 0
        self.description = None
        self.details = None
        self.plan_desc = None
        self.metrics = []
        self.types = {}
        self.submission = -1
        self.completion = None
        self.error = None
        self.error_set = False
        self.jobs = []  # (jobId, status) in Scala Map order of insertion
        self.stages = []
        self.driver_updates = []
        self.metric_values = None
        self.end_events = 0

    def add_metrics(self, ms):
        self.metrics.extend(ms)
        for name, aid, mtype in ms:
            self.types[aid] = mtype

    def set_job(self, jid, status):
        for i, (j, _) in enumerate(self.jobs):
            if j == jid:
                self.jobs[i] = (j, status)
                return
        self.jobs.append((jid, status))

    def snapshot(self):
        return {"id": self.eid, "description": self.description, "planDescription": self.plan_desc,
                "submission": self.submission, "completion": self.completion,
                "error": self.error, "error_set": self.error_set,
                "jobs": J.scala_map_items(list(self.jobs)),
                "metricValues": dict(self.metric_values) if self.metric_values is not None else None}


class SQLListener:
    def __init__(self, store):
        self.store = store
        self.live = {}
        self.stage_metrics = {}
        self.finished = {}
        store.flushers.append(self.flush)

    def flush(self):
        for ex in list(self.live.values()):
            ex.metric_values = self.aggregate(ex)
            self.write(ex)

    def write(self, ex):
        self.store.write("sql", ex.eid, ex.snapshot(), check=True)
        n = len(self.store.kind("sql"))
        if n > MAX_RETAINED_EXECUTIONS:
            done = sorted([e for e in self.store.values("sql") if e["completion"] is not None],
                          key=lambda e: (e["completion"], e["id"]))
            for e in done[:n - MAX_RETAINED_EXECUTIONS]:
                self.store.delete("sql", e["id"])
                self.store.delete("sqlgraph", e["id"])

    def get_or_create(self, eid):
        if eid not in self.live:
            self.live[eid] = LiveExecution(eid)
        return self.live[eid]

    def is_sql_stage(self, sid):
        return any(sid in ex.stages for ex in self.live.values())

    def update(self, ex, force=False):
        if ex.end_events >= len(ex.jobs) + 1:
            self.write(ex)
            self.remove_stale(ex)
            self.live.pop(ex.eid, None)
            self.finished[ex.eid] = ex
        elif force:
            self.write(ex)

    def remove_stale(self, ex):
        active = set()
        for o in self.live.values():
            if o is not ex:
                active.update(o.stages)
        for sid in list(self.stage_metrics):
            if sid not in active:
                del self.stage_metrics[sid]

    def handle(self, kind, ev):
        fn = getattr(self, "on_" + kind, None)
        if fn is not None:
            fn(ev)

    def on_SparkListenerJobStart(self, ev):
        props = ev["props"]
        if props is None:
            raise AttributeError("null properties")
        sid = props.get("spark.sql.execution.id")
        if sid is None:
            return
        eid = int(sid)
        ex = self.live.get(eid)
        if ex is None:
            old = self.finished.get(eid) if eid in self.store.kind("sql") else None
            if old is not None:
                ex = LiveExecution(eid)
                ex.root, ex.description, ex.details = old.root, old.description, old.details
                ex.plan_desc, ex.submission, ex.completion = old.plan_desc, old.submission, old.completion
                ex.add_metrics(old.metrics)
                ex.jobs, ex.stages = list(old.jobs), list(old.stages)
                ex.metric_values = old.metric_values
                ex.end_events = len(ex.jobs) + 1
                self.live[eid] = ex
            else:
                ex = self.get_or_create(eid)
        if ex.types:
            for st in ev["infos"]:
                self.stage_metrics[st.stage_id] = LiveStageMetrics(st.stage_id, 0, st.num_tasks, dict(ex.types))
        ex.set_job(ev["jid"], "RUNNING")
        for s in ev["sids"]:
            if s not in ex.stages:
                ex.stages.append(s)
        self.update(ex, force=True)

    def on_SparkListenerStageSubmitted(self, ev):
        info = ev["info"]
        if not self.is_sql_stage(info.stage_id):
            return
        st = self.stage_metrics.get(info.stage_id)
        if st is not None and st.att != info.attempt:
            self.stage_metrics[info.stage_id] = LiveStageMetrics(info.stage_id, info.attempt, st.num_tasks, st.types)

    def on_SparkListenerJobEnd(self, ev):
        for ex in list(self.live.values()):
            if any(j == ev["jid"] for j, _ in ex.jobs):
                ex.set_job(ev["jid"], "SUCCEEDED" if ev["ok"] else "FAILED")
                ex.end_events += 1
                self.update(ex)

    def on_SparkListenerExecutorMetricsUpdate(self, ev):
        for tid, sid, att, ups in ev["accs"]:
            self._stage_update(sid, att, tid, UNKNOWN_INDEX, ups, False)

    def on_SparkListenerTaskStart(self, ev):
        st = self.stage_metrics.get(ev["sid"])
        if st is not None and st.att == ev["att"]:
            st.register(ev["info"].task_id, ev["info"].index)

    def on_SparkListenerTaskEnd(self, ev):
        if not self.is_sql_stage(ev["sid"]):
            return
        info = ev["info"]
        self._stage_update(ev["sid"], ev["att"], info.task_id, info.index, info.accumulables, info.successful)

    def _stage_update(self, sid, att, tid, idx, ups, ok):
        st = self.stage_metrics.get(sid)
        if st is not None and st.att == att:
            st.update(tid, idx, ok, ups)

    def aggregate(self, ex):
        accum_ids = {m[1] for m in ex.metrics}
        methods = {}
        for name, aid, mtype in ex.metrics:
            if mtype.startswith("v2Custom_"):
                methods[aid] = lambda v, m: "N/A"
            else:
                methods[aid] = (lambda t: (lambda v, m: string_value(t, v, m)))(mtype)
        stages = [self.stage_metrics[s] for s in J.scala_set_items(ex.stages) if s in self.stage_metrics]
        all_metrics, max_all = {}, {}
        for st in stages:
            for aid, vals in st.task_metrics.items():
                if aid in accum_ids:
                    all_metrics[aid] = all_metrics.get(aid, []) + list(vals)
        for st in stages:
            for aid, (val, tid) in st.max_task.items():
                if aid not in accum_ids:
                    continue
                cur = max_all.get(aid, [val, st.sid, st.att, tid])
                if val > cur[0]:
                    cur = [val, st.sid, st.att, tid]
                max_all[aid] = cur
        for aid, value in ex.driver_updates:
            if aid in accum_ids:
                prev = all_metrics.get(aid)
                if prev is not None:
                    if aid in max_all and value > max_all[aid][0]:
                        del max_all[aid]
                    all_metrics[aid] = prev + [value]
                else:
                    all_metrics[aid] = [value]
        agg = {aid: methods[aid](vals, max_all.get(aid, [])) for aid, vals in all_metrics.items()}
        return ex.metric_values if ex.metric_values is not None else agg

    def _plan(self, eid, plan):
        g = build_graph(plan)
        self.store.write("sqlgraph", eid, g)
        ms = {}
        for n in g["all"]:
            for m in n.metrics:
                ms[m[1]] = m
        return list(ms.values())

    def on_SparkListenerSQLExecutionStart(self, n):
        eid = int(n["executionId"])
        ms = self._plan(eid, n.get("sparkPlanInfo") or {})
        ex = self.get_or_create(eid)
        root = n.get("rootExecutionId")
        ex.root = int(root) if root is not None else eid
        ex.description = n.get("description")
        ex.details = n.get("details")
        ex.plan_desc = n.get("physicalPlanDescription")
        ex.add_metrics(ms)
        ex.submission = int(n.get("time", 0))
        self.update(ex)

    def on_SparkListenerSQLAdaptiveExecutionUpdate(self, n):
        eid = int(n["executionId"])
        ms = self._plan(eid, n.get("sparkPlanInfo") or {})
        ex = self.get_or_create(eid)
        ex.plan_desc = n.get("physicalPlanDescription")
        ex.add_metrics(ms)
        self.update(ex)

    def on_SparkListenerSQLAdaptiveSQLMetricUpdates(self, n):
        ex = self.get_or_create(int(n["executionId"]))
        ex.add_metrics([(m.get("name"), int(m.get("accumulatorId")), m.get("metricType"))
                        for m in n.get("sqlPlanMetrics", [])])
        self.update(ex)

    def on_SparkListenerSQLExecutionEnd(self, n):
        ex = self.live.get(int(n["executionId"]))
        if ex is None:
            return
        ex.completion = int(n["time"])
        if "errorMessage" in n and n["errorMessage"] is not None:
            ex.error, ex.error_set = n["errorMessage"], True
        self.update(ex)
        ex.metric_values = self.aggregate(ex)
        self.remove_stale(ex)
        ex.end_events += 1
        self.update(ex, force=True)

    def on_SparkListenerDriverAccumUpdates(self, n):
        ex = self.live.get(int(n["executionId"]))
        if ex is not None:
            ex.driver_updates.extend((int(a), int(b)) for a, b in n.get("accumUpdates", []))
            self.update(ex)


# ---------------------------------------------------------------- resource

def execution_status(e):
    if e["error_set"] and e["error"] == "":
        return "COMPLETED"
    if e["error_set"]:
        return "FAILED"
    if e["completion"] is None:
        return "RUNNING"
    return "FAILED" if any(s == "FAILED" for _, s in e["jobs"]) else "COMPLETED"


def _wscg_id(name):
    pre = "WholeStageCodegen ("
    try:
        return int(name[len(pre):len(name) - 1])
    except ValueError:
        return None


def execution_data(e, graph, details, plan_desc, now_ms):
    running = [j for j, s in e["jobs"] if s == "RUNNING"]
    done = [j for j, s in e["jobs"] if s == "SUCCEEDED"]
    failed = [j for j, s in e["jobs"] if s == "FAILED"]
    end = e["completion"] if e["completion"] is not None else now_ms
    nodes, edges = [], []
    if details:
        values = e["metricValues"] or {}
        wscg = {}
        for n in graph["all"]:
            if n.name.strip().startswith("WholeStageCodegen") and n.cluster:
                for c in n.nodes:
                    wscg[c.id] = _wscg_id(n.name.strip())
        for n in graph["all"]:
            ms = []
            for name, aid, _t in n.metrics:
                if aid in values:
                    v = values[aid]
                    ms.append({"name": name.strip(), "value": v[1:] if v.startswith("\n") else v})
            nodes.append({"nodeId": n.id, "nodeName": n.name.strip(), "wholeStageCodegenId": wscg.get(n.id),
                          "metrics": ms})
        nodes = list(reversed(sorted(nodes, key=lambda x: x["nodeId"])))
        edges = [{"fromId": a, "toId": b} for a, b in graph["edges"]]
    return {"id": e["id"], "status": execution_status(e), "description": e["description"],
            "planDescription": e["planDescription"] if plan_desc else "",
            "submissionTime": J.date(e["submission"]), "duration": end - e["submission"],
            "runningJobIds": running, "successJobIds": done, "failedJobIds": failed,
            "nodes": nodes, "edges": edges}
