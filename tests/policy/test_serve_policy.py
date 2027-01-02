#!/usr/bin/env python3
"""Source policy for `serve` (001c task T008; spec SRV-12; research R2, R8, R11;
ADR 0005 decision 4; ADRs 0007 and 0008).

Capabilities cannot say this alone: `.Net` admits `connect`, and `.Process`
is in the caps only because `std.sys.Signals.Live` carries it. The guards are
two layers in serve/guard.blood (InboundOnly, NoSpawn) that main.blood
provides around every command. This check keeps them the only way in:

1. package.blood: caps exactly [.Env, .Fs, .Stdio, .Random, .Process, .Net,
   .Clock, .Scheduler] (.Scheduler for the replay pipeline's worker threads,
   slice 014, ADR 0012); dependencies exactly uint, lz4 and snappy (ADR 0010)
   and the terminal explorer's tui, terminal and ui.tokens (slice 006, ADR
   0014); no grant; FFI only as `ffi: Ffi {}` with no symbols, and `allow_ffi`
   only on the tui and terminal dependencies (ADR 0014: the terminal host
   reaches termios, poll and signal handlers through std.os.Libc).
2. Outside tests, no source names an outbound, process, DNS, FFI, HTTP-client,
   TLS or wildcard-address operation, or a host layer that would bypass the
   guards. The one FFI exception (slice 006, ADR 0014): `std.os.Libc` is named
   only where it is handed to the terminal host, on the lines of TUI_LIBC, all
   inside the guards; `extern service`, `@c_fn` and an `ffi` block stay
   forbidden in every source, and so does naming any standard-library
   `extern service` (raw libc bindings such as std.sys.ProcSys's `sigaction`
   and `kill`), except std.os.Libc, std.os.ExitCleanup and std.sys.ProcSys
   as capabilities on those lines, and std.sys.ProcSys on the lines of
   TUI_PROCSYS, which re-set a signal inherited as SIG_DFL with SA_SIGINFO
   before the terminal host starts (docs/blood-upstream.md; ADR 0014). `tui.` and `terminal.` names appear only in
   explore/host.blood and on those lines. serve/guard.blood may name what it refuses, in its `fn` lines and
   `fail` lines only.
3. std.sys.Net only under serve/ and testhooks/.
4. Clocks: the wall clock only in serve/wire.blood (the Date header);
   std.perf.now_ns only in serve/conn.blood and serve/server.blood (ADR 0008).
   std.perf.heap_bytes, which store tests read, is not a clock.
5. Only main.blood and testhooks/main.blood have a `provide` outside tests.
   main's `main` is exactly `provide { std.sys.Host } { provide { InboundOnly,
   NoSpawn, std.tasks.PoolTasks } { ... } }` (PoolTasks for the replay
   pipeline, slice 014), with every command dispatched inside the inner block,
   and serve is run with `Faults.none()`; testhooks' layers sit inside the same
   guards.
6. `Faults` is constructed only by `Faults.none()` and under testhooks/, and
   no module outside testhooks/ names it.
7. Inside the guards, both mains begin by opening two signal watchers
   (`open_signals()`), before the arguments are read or anything else runs,
   so a signal meets the default action only while the process is still
   being started (registry.md's known limit; PR #4's second run).

Planted violations are checked in memory against the same functions.

Usage:
    python3 -I tests/policy/test_serve_policy.py
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

CAPS = sorted([".Env", ".Fs", ".Stdio", ".Random", ".Process", ".Net", ".Clock", ".Scheduler"])
DEPS = ["lz4", "snappy", "terminal", "tui", "ui.tokens", "uint"]
FFI_DEPS = ["terminal", "tui"]
# (file, the start of the one line) where std.os.Libc may be named (slice 006).
TUI_LIBC = [
    ("main.blood", "return provide { std.os.Libc, std.os.ExitCleanup, terminal.HostSys, terminal.TermWakeCtlSys, std.sys.ProcSys } {"),
    ("cli/tui.blood", "pub fn tui_main_watched("),
    # The terminal's size for the loading screen, read before the host opens.
    ("cli/tui.blood", "pub fn tui_prepare("),
    ("explore/host.blood", "pub fn explore_run("),
    ("explore/host.blood", "pub fn explore_size("),
]
TUI_FILES = {"explore/host.blood"}

FORBIDDEN = [
    (r"\bconnect\w*\s*\(", "an outbound connect"),
    (r"\bsend_to\s*\(", "a datagram send"),
    (r"\bjoin_multicast", "multicast"),
    (r"\bset_broadcast", "broadcast"),
    (r"std\.sys\.Net\.(socket|bind)\b", "a raw socket or bind"),
    (r"std\.sys\.Net\.Live|SystemProcess|std\.sys\.Process\.Live", "a host layer that bypasses the guards"),
    (r"std\.sys\.(run\w*|spawn\w*|command)\b|std\.sys\.Process\.", "running a program"),
    (r"std\.sys\.IoChild|std\.sys\.Command\b", "child processes"),
    (r"@c_fn|\bextern\s+service|\bffi\b", "FFI"),
    # The standard library's raw libc bindings (`extern service` in Blood
    # 0.0.26's std.sig), other than the two the terminal host is handed.
    # std.sys.ProcSys has its own rule (TUI_PROCSYS).
    (r"\bstd\.os\.(Argv|FdAtSys|KqueueSys|UnameSys|EpollSys|RandomSys)\b|\bstd\.sys\.(SleepSys|FsSys|EnvSys)\b|\bstd\.test\.TrapChild\b",
     "FFI (a standard-library libc binding)"),
    (r"\bDns\b|from_dns|HostLookup|getaddrinfo|std\.sys\.resolve", "name resolution"),
    (r"\bhttp\.|\btls\.|ClientRequest|ClientFetch", "an HTTP or TLS client"),
    (r"unspecified(_v6)?\s*\(|ANY_ADDR|0\.0\.0\.0|Ipv4Addr\.UNSPECIFIED|Ipv6Addr\.UNSPECIFIED", "a wildcard address"),
]
# A read of the wall clock: std.time's current-time functions or a call on
# the std.sys.Clock service. Naming the service in a `needs` row is not a read.
WALL = re.compile(r"\bstd\.time\.(wall\w*|now\w*)|\bstd\.sys\.Clock\.\w+")
MONO = re.compile(r"\bstd\.perf\.now_ns\b")
WALL_FILES = {"serve/wire.blood"}
MONO_FILES = {"serve/conn.blood", "serve/server.blood"}


def tracked():
    out = subprocess.run(["git", "ls-files", "-z", "--", "*.blood"], cwd=harness.ROOT, stdout=subprocess.PIPE, check=True)
    files = [f for f in out.stdout.decode().split("\0") if f and not f.startswith("spikes/")]
    # Files this slice adds before they are committed are checked too.
    for d in ("serve", "testhooks"):
        p = os.path.join(harness.ROOT, d)
        if os.path.isdir(p):
            for name in os.listdir(p):
                rel = "%s/%s" % (d, name)
                if name.endswith(".blood") and rel not in files:
                    files.append(rel)
    return sorted(files)


def code_lines(text):
    return [line.split("//", 1)[0] for line in text.splitlines()]


def is_test(rel):
    return rel.endswith("_tests.blood") or rel.startswith("tests/")


def block_at(text, i):
    start = text.index("{", i)
    depth = 0
    for j in range(start, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return start, j
    raise ValueError("unbalanced braces")


def check_manifest(manifest):
    problems = []
    caps = re.search(r"caps:\s*\[([^\]]*)\]", manifest)
    granted = sorted(c.strip() for c in caps.group(1).split(",") if c.strip()) if caps else []
    if granted != CAPS:
        problems.append("caps %s, want %s" % (granted, CAPS))
    deps = sorted(re.findall(r'Dep\s*\{\s*name:\s*"([^"]+)"', manifest))
    if deps != DEPS:
        problems.append("deps %s, want %s" % (deps, DEPS))
    rest = manifest
    if len(re.findall(r"\bffi\b", rest)) != 1 or not re.search(r"^\s*ffi: Ffi \{\}\s*$", rest, re.M):
        problems.append("package.blood's FFI is not exactly one `ffi: Ffi {}` with no symbols")
    rest = re.sub(r"^\s*ffi: Ffi \{\}\s*$", "", rest, count=1, flags=re.M)
    for m in re.finditer(r'Dep\s*\{[^}]*\}', manifest):
        name = re.search(r'name:\s*"([^"]+)"', m.group(0)).group(1)
        if "allow_ffi" in m.group(0):
            if name not in FFI_DEPS or "allow_ffi: true" not in m.group(0):
                problems.append("package.blood allows FFI for %s" % name)
            rest = rest.replace(m.group(0), m.group(0).replace("allow_ffi: true", ""))
    for word in ("grants", "ffi", "allow_ffi", "allow_callbacks", "Grant"):
        if re.search(r"\b%s\b" % word, rest):
            problems.append("package.blood names %s" % word)
    return problems


# The only lines, whole, where std.sys.ProcSys (raw libc bindings) may be used:
# clear_inherited_siginfo in cli/tui.blood reads each signal Blood's terminal
# host handles and re-sets one inherited as SIG_DFL with SA_SIGINFO, because
# Blood 0.0.26's host installs no handler for it and the signal then ends
# bloodpipe without restoring the terminal (docs/blood-upstream.md; ADR 0014).
# Each must appear exactly once. They go when Blood fixes the host.
TUI_PROCSYS = [
    ("cli/tui.blood", "priv fn clear_inherited_siginfo() needs { std.sys.ProcSys } {"),
    ("cli/tui.blood", "let read = try std.sys.ProcSys.darwin_sigaction(sig, .None, mut cur)"),
    ("cli/tui.blood", "let _ = try std.sys.ProcSys.darwin_sigaction(sig, .Some(plain), mut cur)"),
]


def procsys_problem(rel, line):
    """Why this line's use of std.sys.ProcSys is not allowed, or None: as a
    capability on a TUI_LIBC line, or on a TUI_PROCSYS line."""
    if not re.search(r"\bstd\.sys\.ProcSys\b", line):
        return None
    if (rel, line.strip()) in TUI_PROCSYS:
        return None
    if tui_libc_line(rel, line) and not re.search(r"\bstd\.sys\.ProcSys\.", line):
        return None
    return "FFI (a standard-library libc binding: std.sys.ProcSys outside the terminal host's lines and TUI_PROCSYS)"


def tui_libc_line(rel, line):
    """Whether this line is one of TUI_LIBC's (slice 006)."""
    s = line.strip()
    return any(rel == f and s.startswith(start) for f, start in TUI_LIBC)


def check_sources(sources):
    """sources: {rel: text}. Returns a list of problems."""
    problems = []
    for rel, text in sorted(sources.items()):
        lines = code_lines(text)
        test = is_test(rel)
        for n, line in enumerate(lines, 1):
            where = "%s:%d" % (rel, n)
            if re.search(r"\bstd\.sys\.Net\b", line) and not rel.startswith(("serve/", "testhooks/")):
                problems.append("%s: std.sys.Net outside serve/ and testhooks/: %s" % (where, line.strip()))
            if test:
                continue
            if WALL.search(line) and rel not in WALL_FILES:
                problems.append("%s: a wall-clock read outside serve/wire.blood: %s" % (where, line.strip()))
            if MONO.search(line) and rel not in MONO_FILES:
                problems.append("%s: std.perf.now_ns outside serve/conn.blood and serve/server.blood: %s" % (where, line.strip()))
            if rel == "serve/guard.blood":
                s = line.strip()
                if re.match(r"fn \w+\(", s) or s.startswith("fail ") or s in ("}", "..", ""):
                    continue
            if rel.startswith("testhooks/") and "std.sys.Net.listen" in line:
                pass
            for pat, why in FORBIDDEN:
                # package.blood's FFI block is check_manifest's to judge.
                if rel == "package.blood" and why == "FFI":
                    continue
                if re.search(pat, line):
                    problems.append("%s: %s: %s" % (where, why, line.strip()))
            if re.search(r"\bstd\.os\.Libc\b", line) and not tui_libc_line(rel, line):
                problems.append("%s: FFI (std.os.Libc outside the terminal host's lines): %s" % (where, line.strip()))
            why = procsys_problem(rel, line)
            if why:
                problems.append("%s: %s: %s" % (where, why, line.strip()))
            if re.search(r"\bstd\.os\.ExitCleanup\b", line) and not tui_libc_line(rel, line):
                problems.append("%s: FFI (std.os.ExitCleanup outside the terminal host's lines): %s" % (where, line.strip()))
            if re.search(r"(?<![\w.])(tui|terminal)\.[A-Za-z]", line) and rel not in TUI_FILES and not tui_libc_line(rel, line):
                problems.append("%s: the terminal packages named outside explore/host.blood: %s" % (where, line.strip()))
            if re.search(r"\bprovide\s*\{", line) and rel not in ("main.blood", "testhooks/main.blood"):
                problems.append("%s: only main.blood and testhooks/main.blood may provide: %s" % (where, line.strip()))
            if re.search(r"\btesthooks\b", line) and not rel.startswith("testhooks/"):
                problems.append("%s: names testhooks: %s" % (where, line.strip()))
            if re.search(r"(?<!struct )\bFaults\s*\{", line) and not rel.startswith("testhooks/") and not in_faults_none(text, n):
                problems.append("%s: constructs Faults outside Faults.none(): %s" % (where, line.strip()))
    for f, whole in TUI_PROCSYS:
        count = sum(1 for l in code_lines(sources.get(f, "")) if l.strip() == whole)
        if count != 1:
            problems.append("%s: FFI (a TUI_PROCSYS line appears %d times, not once): %s" % (f, count, whole))
    problems += check_main(sources.get("main.blood", ""))
    if "testhooks/main.blood" in sources:
        problems += check_hooks(sources["testhooks/main.blood"])
    return problems


def in_faults_none(text, line_no):
    m = re.search(r"fn Faults\.none\(\)[^{]*", text)
    if not m:
        return False
    start, end = block_at(text, m.end() - 1 if text[m.end() - 1] == "{" else m.end())
    first = text.count("\n", 0, start) + 1
    last = text.count("\n", 0, end) + 1
    return first <= line_no <= last


def main_body(text):
    stripped = "\n".join(code_lines(text))
    m = re.search(r"pub fn main\(\)[^{]*", stripped)
    if not m:
        return None, stripped
    s, e = block_at(stripped, m.end())
    return stripped[s + 1:e].strip(), stripped


def check_main(text):
    problems = []
    body, stripped = main_body(text)
    if body is None:
        return ["main.blood: no main"]
    host = re.match(r"provide \{ std\.sys\.Host \} \{", body)
    if not host:
        return ["main.blood: main's body is not exactly `provide { std.sys.Host } { ... }`"]
    hs, he = block_at(body, host.end() - 1)
    if body[he + 1:].strip():
        problems.append("main.blood: code after the host provide")
    inner = body[hs + 1:he].strip()
    guards = re.match(r"provide \{ InboundOnly, NoSpawn, std\.tasks\.PoolTasks \} \{", inner)
    if not guards:
        return problems + ["main.blood: the host provide does not hold exactly `provide { InboundOnly, NoSpawn, std.tasks.PoolTasks } { ... }`"]
    gs, ge = block_at(inner, guards.end() - 1)
    if inner[ge + 1:].strip():
        problems.append("main.blood: code after the guard provide, outside the guards")
    guarded = inner[gs + 1:ge]
    problems += signals_first("main.blood", guarded, "")
    if not re.search(r"serve_main(_watched)?\(", guarded):
        problems.append("main.blood: serve is not dispatched inside the guards")
    for m in re.finditer(r"serve_main(?:_watched)?\(([^\n]*)\)", stripped):
        if "Faults.none()" not in m.group(1):
            problems.append("main.blood: serve_main is called without Faults.none(): %s" % m.group(0))
    outside = stripped.replace(guarded, "")
    if not re.search(r"tui_main_watched\(", guarded):
        problems.append("main.blood: tui is not dispatched inside the guards")
    for call in ("run(", "api_main(", "serve_main(", "run_watched(", "api_main_watched(", "serve_main_watched(", "tui_main_watched(", "write_outcome("):
        if re.search(r"(?<![\w.])%s" % re.escape(call), outside.split("pub fn main()", 1)[1].split("\npub fn", 1)[0]):
            problems.append("main.blood: %s is reachable outside the guards" % call)
    return problems


def check_hooks(text):
    stripped = "\n".join(code_lines(text))
    m = re.search(r"pub fn main\(\)[^{]*", stripped)
    if not m:
        return ["testhooks/main.blood: no main"]
    s, e = block_at(stripped, m.end())
    body = stripped[s + 1:e].strip()
    host = re.match(r"provide \{ std\.sys\.Host \} \{", body)
    if not host:
        return ["testhooks/main.blood: main is not `provide { std.sys.Host } { ... }`"]
    hs, he = block_at(body, host.end() - 1)
    inner = body[hs + 1:he].strip()
    if not re.match(r"provide \{ bloodpipe\.InboundOnly, bloodpipe\.NoSpawn, std\.tasks\.PoolTasks \} \{", inner):
        return ["testhooks/main.blood: its layers are not inside InboundOnly and NoSpawn"]
    gs, ge = block_at(inner, inner.index("{", len("provide { bloodpipe.InboundOnly, bloodpipe.NoSpawn, std.tasks.PoolTasks }")))
    if inner[ge + 1:].strip() or body[he + 1:].strip():
        return ["testhooks/main.blood: code outside the guards"]
    return signals_first("testhooks/main.blood", inner[gs + 1:ge], "bloodpipe.")


def signals_first(rel, guarded, prefix):
    """Rule 7: the first two statements open the signal watchers."""
    stmts = [l.strip() for l in guarded.strip().split("\n") if l.strip()]
    want = re.compile(r"let \w+ = %sopen_signals\(\)$" % re.escape(prefix))
    if len(stmts) < 2 or not want.match(stmts[0]) or not want.match(stmts[1]):
        return ["%s: main does not open its two signal watchers before anything else: %r" % (rel, stmts[:2])]
    return []


def read(rel):
    with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
        return f.read()


def main():
    suite = harness.Suite("test_serve_policy")
    manifest = read("package.blood")
    suite.equal("package.blood: caps, deps, grants and FFI", check_manifest(manifest), [])
    files = tracked()
    sources = {rel: read(rel) for rel in files}
    suite.check("serve/ sources are scanned", sum(1 for f in files if f.startswith("serve/")) >= 4, files[:5])
    problems = check_sources(sources)
    for p in problems:
        suite.check(p, False)
    suite.check("no policy problem in the tree", not problems, len(problems))

    # Planted violations must each be caught (research R2).
    def planted(rel, text, extra=None):
        copy = dict(sources)
        copy[rel] = text
        if extra:
            copy.update(extra)
        return check_sources(copy)

    def caught(label, probs, needle):
        suite.check("planted %s is caught" % label, any(needle in p for p in probs), probs[:3])

    caught("connect in report/", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() { let fd = std.sys.Net.connect(a, .None)? }\n"), "outbound connect")
    caught("clock read in report/", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() -> u64 { std.perf.now_ns() }\n"), "std.perf.now_ns outside")
    caught("wall clock in serve/conn.blood", planted("serve/planted.blood",
           "namespace bloodpipe\nfn x() -> i64 { std.time.wall_ns() }\n"), "wall-clock read")
    caught("a Clock service call in report/", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() -> i64 { std.sys.Clock.now_ns() }\n"), "wall-clock read")
    caught("spawn in cli/", planted("cli/planted.blood",
           "namespace bloodpipe\nfn x() { std.sys.spawn_io(std.sys.command(\"/bin/sh\"), o)? }\n"), "running a program")
    caught("wildcard listen", planted("serve/planted.blood",
           "namespace bloodpipe\nfn x() { std.sys.Net.listen(std.sys.SocketAddr.unspecified(0), o)? }\n"), "wildcard")
    caught("provide outside main", planted("cli/planted.blood",
           "namespace bloodpipe\nfn x() { provide { std.sys.Host } { y() } }\n"), "only main.blood")
    caught("Faults constructed outside testhooks", planted("serve/planted.blood",
           "namespace bloodpipe\nfn x() -> Faults { Faults { fail_after: 1 } }\n"), "constructs Faults")
    main_src = sources["main.blood"]
    outside = re.sub(r"provide \{ InboundOnly, NoSpawn, std\.tasks\.PoolTasks \} \{", "{", main_src, count=1)
    caught("dispatch outside the guards", planted("main.blood", outside), "InboundOnly, NoSpawn")
    late = main_src.replace("            let first = open_signals()\n            let second = open_signals()\n            let args = std.os.args()\n",
                            "            let args = std.os.args()\n            let first = open_signals()\n            let second = open_signals()\n")
    suite.check("the planted late watchers differ from main.blood", late != main_src, "")
    caught("watchers opened after the arguments", planted("main.blood", late), "before anything else")
    hooks_src = sources["testhooks/main.blood"]
    late_hooks = hooks_src.replace("            let load_w = bloodpipe.open_signals()\n", "", 1).replace(
        "            let h = th_parse(std.os.args())\n", "            let h = th_parse(std.os.args())\n            let load_w = bloodpipe.open_signals()\n", 1)
    suite.check("the planted late hook watcher differs from testhooks/main.blood", late_hooks != hooks_src, "")
    caught("a hook watcher opened after the arguments", planted("testhooks/main.blood", late_hooks), "before anything else")
    tail = main_src.replace("Faults.none()", "Faults.hooked()")
    if tail != main_src:
        caught("serve without Faults.none()", planted("main.blood", tail), "without Faults.none()")
    suite.check("planted bad manifest is caught",
                bool(check_manifest(manifest.replace(", .Scheduler]", "]"))), "")
    caught("std.os.Libc outside the terminal host's lines", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() needs { std.os.Libc } { y() }\n"), "std.os.Libc outside")
    tui_src = sources["cli/tui.blood"]
    read_line = TUI_PROCSYS[1][1]
    set_line = TUI_PROCSYS[2][1]
    caught("a second copy of the mitigation's write", planted("cli/tui.blood",
           tui_src.replace(set_line, set_line + "\n            " + set_line)), "appears 2 times")
    for label, other in (("ProcSys.signal in cli/tui.blood", "let read = std.sys.ProcSys.signal(std.os.SIGHUP, std.os.SIG_DFL)"),
                         ("ProcSys.kill in cli/tui.blood", "let read = try std.sys.ProcSys.kill(0, std.os.SIGHUP)"),
                         ("linux_sigaction in cli/tui.blood", "let read = try std.sys.ProcSys.linux_sigaction(sig, .None, mut cur)"),
                         ("darwin_sigaction on another signal variable", "let read = try std.sys.ProcSys.darwin_sigaction(std.os.SIGPIPE, .None, mut cur)")):
        caught(label, planted("cli/tui.blood", tui_src.replace(read_line, other)), "std.sys.ProcSys outside")
    caught("the mitigation's call outside cli/tui.blood", planted("report/planted.blood",
           "namespace bloodpipe\nfn x(sig: i32) needs { std.sys.ProcSys } {\n    let cur = std.os.DarwinSigaction { handler: 0u64, mask: 0u32, flags: 0 }\n"
           "    let read = try std.sys.ProcSys.darwin_sigaction(sig, .None, mut cur)\n}\n"), "std.sys.ProcSys outside")
    caught("std.sys.ProcSys on another function's needs row in cli/tui.blood", planted("cli/tui.blood",
           tui_src + "\npriv fn other() needs { std.sys.ProcSys } { }\n"), "std.sys.ProcSys outside")
    caught("std.sys.FsSys named", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() needs { std.sys.FsSys } { y() }\n"), "standard-library libc binding")
    caught("std.os.ExitCleanup outside the terminal host's lines", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() needs { std.os.ExitCleanup } { y() }\n"), "ExitCleanup outside")
    caught("an extern service", planted("explore/planted.blood",
           "namespace bloodpipe\nextern service Evil { fn connect(fd: i32) -> i32 = \"connect\" }\n"), "FFI")
    caught("terminal named outside explore/host.blood", planted("report/planted.blood",
           "namespace bloodpipe\nfn x() -> bool { terminal.has_term_hazard(\"a\") }\n"), "terminal packages named outside")
    caught("tui dispatched outside the guards", planted("main.blood", main_src.replace("tui_main_watched(", "tui_main_elsewhere(")),
           "tui is not dispatched")
    suite.check("planted FFI symbols are caught",
                bool(check_manifest(manifest.replace("ffi: Ffi {}", 'ffi: Ffi { symbols: ["connect"] }'))), "")
    suite.check("planted allow_ffi on another dependency is caught",
                bool(check_manifest(manifest.replace('Dep { name: "uint", source: .Blood }', 'Dep { name: "uint", source: .Blood, allow_ffi: true }'))), "")
    suite.check("planted extra dependency is caught",
                bool(check_manifest(manifest.replace('deps: [', 'deps: [Dep { name: "http", source: .Blood }, '))), "")
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
