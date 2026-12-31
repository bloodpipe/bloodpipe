#!/usr/bin/env python3
"""Self-test of tools/compat/matrix.py (slice 004 task T048; PUB-02, PUB-03).

Builds fixed sources in a temporary git repository (two capture manifests,
a corpus lock, a golden index, a reproduction record, a rows file, a local
report and one product source), writes CI reports beside it, and runs
matrix.py against them with --root and --out. It checks:

* the contract's four row rules in order: a refused row whose test passes
  reads refused even when its fixture is missing; a refused or partial row
  whose test failed reads untested; a partial row reads partial; the rest
  read supported;
* a test absent from the reports, a row without tests, a missing fixture and
  a capture that did not reproduce (committed, or generated and listed only
  in a golden index) each give untested;
* a row passing on one platform says so, and two platform reports are merged
  by test ID;
* a local row passes from the local report, is marked local and names its
  reproduce command, survives a change outside the product sources, and reads
  untested once a product source changes after the local report's commit;
* a local report whose commit is not in the history gives exit 2 with a clear
  error and writes nothing;
* --check exits 0 when only the header's commit or date differs and 1 on a
  one-byte difference in the rows.

Needs git; no network and no binary.

Usage:
    python3 -I tools/compat/matrix_tests.py
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MATRIX = os.path.join(HERE, "matrix.py")

FAILURES = []


def check(label, ok, detail=""):
    if ok:
        print("ok   %s" % label)
    else:
        print("FAIL %s%s" % (label, (": %s" % detail) if detail else ""))
        FAILURES.append(label)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        if isinstance(content, str):
            f.write(content)
        else:
            json.dump(content, f, indent=1)
            f.write("\n")


def git_env(home):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"HOME": home, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_AUTHOR_NAME": "matrix-test", "GIT_AUTHOR_EMAIL": "matrix-test@example.invalid",
                "GIT_COMMITTER_NAME": "matrix-test", "GIT_COMMITTER_EMAIL": "matrix-test@example.invalid"})
    return env


def git(root, env, *args):
    p = subprocess.run(["git"] + list(args), cwd=root, env=env, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("git %s failed: %s" % (" ".join(args), p.stderr))
    return p.stdout.strip()


def commit_all(root, env, message):
    git(root, env, "add", "-A")
    git(root, env, "commit", "-q", "-m", message)
    return git(root, env, "rev-parse", "HEAD")


def manifest(version, case, kind):
    return {
        "manifest_version": 1, "case": case, "synthetic": True,
        "runtime": {"spark_version": version},
        "layout": {"kind": kind, "segments": 1},
        "files": [{"path": "events/app-%s" % case, "bytes": 10, "sha256": sha(case)}],
    }


def row(rid, expected="supported", fixtures=("fx1:4.1.4/plain",), tests=("suite/both.py",), code=None,
        command="analyse", reproduce=None):
    r = {"id": rid, "command": command, "spark": "4.1.4", "layout": rid, "codec": "plain", "vendor": "Spark",
         "archive": "none", "fixtures": list(fixtures), "vectors": [], "tests": list(tests),
         "expected": expected, "code": code}
    if reproduce:
        r["reproduce"] = reproduce
    return r


FETCH = "python3 -I fixtures/fetch.py fetch demo"
CAPTURE = "fixtures/capture/capture.sh 4.1.4 zstd-l21"

ROWS = [
    row("r-supported"),
    row("r-one-platform", tests=["suite/linux-only.py"]),
    row("r-merged", tests=["suite/both.py", "suite/split.py"]),
    row("r-partial", expected="partial", fixtures=["fx1:4.1.4/abrupt-plain"], code="IN_PROGRESS_INPUT"),
    row("r-partial-failed", expected="partial", fixtures=["fx1:4.1.4/abrupt-plain"], code="IN_PROGRESS_INPUT",
        tests=["suite/failing.py"]),
    row("r-refused", expected="refused", fixtures=["fx1:4.1.4/no-such-case"], code="UNSUPPORTED_LAYOUT"),
    row("r-refused-failed", expected="refused", code="UNSUPPORTED_LAYOUT", tests=["suite/failing.py"]),
    row("r-absent-test", tests=["suite/absent.py"]),
    row("r-no-test", tests=[]),
    row("r-missing-fixture", fixtures=["fx1:4.1.4/no-such-case"]),
    row("r-not-reproduced", fixtures=["fx1:4.1.4/zstd"]),
    row("r-local", fixtures=["fetched:demo/files/logs/a.json"], tests=["suite/local.py"], reproduce=FETCH),
    row("r-local-generated", fixtures=["fx1:4.1.4/zstd-l21"], tests=["suite/local.py"], reproduce=CAPTURE),
    row("r-local-unreproduced", fixtures=["fx1:4.1.4/plain-rolling"], tests=["suite/local.py"],
        reproduce="fixtures/capture/capture.sh 4.1.4 plain-rolling"),
    dict(row("r-api", command="api"), derived="as a gzip copy built by the test"),
]


def report(platform, commit, date, results, local=False):
    return {"format": 1, "commit": commit, "platform": platform, "date": date, "local": local,
            "suites": [{"id": k, "result": v} for k, v in results]}


LINUX = [("suite/both.py", "pass"), ("suite/linux-only.py", "pass"), ("suite/failing.py", "pass"),
         ("suite/split.py", "pass")]
MACOS = [("suite/both.py", "pass"), ("suite/failing.py", "fail"), ("suite/split.py", "pass")]


def build(root, env):
    os.makedirs(root)
    git(root, env, "init", "-q")
    for case, kind in (("plain", "single-file"), ("abrupt-plain", "single-file"), ("zstd", "single-file")):
        write(os.path.join(root, "fixtures", "spark", "4.1.4", case, "MANIFEST.json"), manifest("4.1.4", case, kind))
    write(os.path.join(root, "fixtures", "corpus.lock.json"), {
        "lock_version": 1,
        "sources": {"demo": {"commit": "0" * 40, "licence": "Apache-2.0", "redaction_review": "not reviewed",
                             "files": [{"path": "logs/a.json", "bytes": 3, "sha256": sha("a")}]}},
    })
    write(os.path.join(root, "goldens", "shs-4.1.4", "index.json"), {
        "server": {"spark_version": "4.1.4"},
        "inputs": [
            {"input_id": "fx1-4.1.4-plain", "refs": ["fx1:4.1.4/plain"], "input_sha256": sha("plain"),
             "location": "committed", "loaded": True, "listed": True},
            {"input_id": "fx1-4.1.4-zstd-l21", "refs": ["fx1:4.1.4/zstd-l21"], "input_sha256": sha("l21"),
             "location": "local", "loaded": True, "listed": True},
            {"input_id": "fx1-4.1.4-plain-rolling", "refs": ["fx1:4.1.4/plain-rolling"],
             "input_sha256": sha("rolling"), "location": "local", "loaded": True, "listed": True},
        ],
    })
    write(os.path.join(root, "fixtures", "reproduction.json"), [
        {"version": "4.1.4", "case": "plain", "outcome": "reproduced"},
        {"version": "4.1.4", "case": "abrupt-plain", "outcome": "reproduced"},
        {"version": "4.1.4", "case": "zstd", "outcome": "not_reproduced"},
        {"version": "4.1.4", "case": "zstd-l21", "outcome": "reproduced"},
    ])
    write(os.path.join(root, "tools", "compat", "rows.json"), {
        "format": 1, "commands": ["analyse", "diff", "api", "serve"], "rows": ROWS,
        "out_of_scope": [{"kind": "Spark 2.4.", "basis": "Test basis."}],
    })
    write(os.path.join(root, "cli", "main.blood"), "fn main() {}\n")
    write(os.path.join(root, "docs", "notes.md"), "Notes.\n")
    base = commit_all(root, env, "fixed sources")
    write(os.path.join(root, "tests", "report-local.json"),
          report("macos-arm64", base, "2027-01-01", [("suite/local.py", "pass")], local=True))
    commit_all(root, env, "local report")
    return base


def run(root, out, reports, *extra):
    return subprocess.run([sys.executable, "-I", MATRIX, "--root", root, "--out", out] + list(extra) + reports,
                          capture_output=True, text=True, timeout=120)


def cells(text, rid):
    """The cells of the table row whose input kind holds rid (rows here have unique layouts)."""
    for line in text.splitlines():
        if line.startswith("|") and (", %s," % rid) in line:
            return [c.strip() for c in line.strip().strip("|").split("|")]
    return None


COLUMNS = ["kind", "fixture", "result", "code", "tests", "platforms"]


def get(text, rid):
    c = cells(text, rid)
    if c is None or len(c) != len(COLUMNS):
        return None
    return dict(zip(COLUMNS, c))


def expect_result(text, rid, want, label=None):
    r = get(text, rid)
    got = r["result"] if r else None
    ok = got is not None and (got == want or got.startswith(want + " ") or got.startswith(want + ":"))
    check(label or "%s reads %s" % (rid, want), ok, "got %r" % got)
    return r


def main():
    if not os.path.exists(MATRIX):
        print("FAIL tools/compat/matrix.py does not exist")
        return 1
    with tempfile.TemporaryDirectory(prefix="matrix-tests-") as tmp:
        env = git_env(tmp)
        os.environ.update({k: v for k, v in env.items() if k.startswith("GIT_") or k == "HOME"})
        root = os.path.join(tmp, "repo")
        build(root, env)
        reports = os.path.join(tmp, "reports")
        linux = os.path.join(reports, "linux.json")
        macos = os.path.join(reports, "macos.json")
        write(linux, report("linux-x86_64", "a" * 40, "2027-01-02", LINUX))
        write(macos, report("macos-arm64", "a" * 40, "2027-01-02", MACOS))
        out = os.path.join(root, "docs", "compatibility.md")

        p = run(root, out, [linux, macos])
        check("matrix.py exits 0 on the fixed sources", p.returncode == 0, p.stderr[-600:])
        text = open(out).read() if os.path.exists(out) else ""
        head = text.split("\n## ", 1)[0]
        check("the header states the reports' commit", "a" * 12 in head, head)
        check("the header states the reports' date", "2027-01-02" in head, head)
        for command in ("analyse", "diff", "api", "serve"):
            check("a table for %s" % command, ("\n## %s" % command) in text)

        # The four rules, in order.
        r = expect_result(text, "r-refused", "refused",
                          "rule 1 before rule 2: a refused row whose test passes reads refused despite a missing fixture")
        check("a refused row prints its refusal code", r is not None and "UNSUPPORTED_LAYOUT" in r["code"], r)
        expect_result(text, "r-refused-failed", "untested", "a refused row whose test failed reads untested")
        expect_result(text, "r-partial-failed", "untested",
                      "rule 2 before rule 3: a partial row whose test failed on one platform reads untested")
        r = expect_result(text, "r-partial", "partial", "rule 3: a passing partial kind reads partial")
        check("a partial row prints its code", r is not None and "IN_PROGRESS_INPUT" in r["code"], r)
        r = expect_result(text, "r-supported", "supported", "rule 4: a passing row reads supported")
        check("a row lists its tests", r is not None and "suite/both.py" in r["tests"], r)
        check("a row shows its fixture's ID and short digest",
              r is not None and "fx1:4.1.4/plain" in r["fixture"] and sha("plain")[:12] in r["fixture"], r)

        # Untested causes.
        r = expect_result(text, "r-absent-test", "untested", "a test absent from every report gives untested")
        check("the cause names the absent test", r is not None and "suite/absent.py" in r["result"], r)
        expect_result(text, "r-no-test", "untested", "a row without tests gives untested")
        r = expect_result(text, "r-missing-fixture", "untested", "a fixture missing from the sources gives untested")
        check("the cause names the missing fixture", r is not None and "no-such-case" in r["result"], r)
        expect_result(text, "r-not-reproduced", "untested", "a capture that did not reproduce gives untested")

        # Platforms.
        r = get(text, "r-supported")
        check("a test passing on both reports is merged by test ID into two platforms",
              r is not None and r["platforms"] == "linux-x86_64, macos-arm64", r)
        r = expect_result(text, "r-one-platform", "supported")
        check("a single-platform pass is printed as such",
              r is not None and r["platforms"] == "linux-x86_64 only", r)
        r = get(text, "r-merged")
        check("two tests merged across reports keep both platforms",
              r is not None and r["platforms"] == "linux-x86_64, macos-arm64", r)
        r = expect_result(text, "r-api", "supported", "the api table is computed by the same rules")
        check("a derived input says how the test builds it", r is not None and "as a gzip copy" in r["fixture"], r)

        # Local rows.
        r = expect_result(text, "r-local", "supported", "a local row passes from the local report")
        check("a local row is marked local", r is not None and "local" in r["result"], r)
        check("a local row names its reproduce command", r is not None and FETCH in r["fixture"], r)
        check("a local row's platform is the local report's, once",
              r is not None and r["platforms"] == "macos-arm64 only", r)
        r = expect_result(text, "r-local-generated", "supported",
                          "a local capture listed only in a golden index resolves and passes")
        check("a local capture names its capture command", r is not None and CAPTURE in r["fixture"], r)
        r = expect_result(text, "r-local-unreproduced", "untested",
                          "a generated capture without a reproduction record gives untested")
        check("the cause names the capture", r is not None and "not reproduced" in r["result"], r)
        tail = text.split("\n## ", 1)[1] if "\n## " in text else ""
        check("the closing section lists the out-of-scope kinds with their basis",
              "Spark 2.4." in tail and "Test basis." in tail)
        check("the closing section lists each local fixture with its command",
              "fetched:demo/files/logs/a.json" in tail.split("Local-only")[-1] and FETCH in tail.split("Local-only")[-1])

        # A change outside the product sources keeps local rows; a product change lapses them.
        write(os.path.join(root, "docs", "notes.md"), "Notes, edited.\n")
        write(os.path.join(root, "tests", "new_suite.py"), "pass\n")
        commit_all(root, env, "docs and tests only")
        p = run(root, out, [linux, macos])
        text = open(out).read()
        expect_result(text, "r-local", "supported", "a change to docs/ and tests/ only keeps a local row")
        write(os.path.join(root, "cli", "main.blood"), "fn main() { }\n")
        commit_all(root, env, "product change")
        p = run(root, out, [linux, macos])
        text = open(out).read()
        r = expect_result(text, "r-local", "untested",
                          "a product source changed after the local report's commit lapses a local row")
        check("the lapse names its cause", r is not None and "product source" in r["result"], r)
        expect_result(text, "r-local-generated", "untested", "every local row lapses")
        expect_result(text, "r-supported", "supported", "rows on the CI reports do not lapse")

        # --check.
        same = run(root, out, [linux, macos], "--check")
        check("--check exits 0 on the same reports", same.returncode == 0, same.stdout + same.stderr)
        linux2 = os.path.join(reports, "linux2.json")
        macos2 = os.path.join(reports, "macos2.json")
        write(linux2, report("linux-x86_64", "b" * 40, "2027-03-04", LINUX))
        write(macos2, report("macos-arm64", "b" * 40, "2027-03-04", MACOS))
        moved = run(root, out, [linux2, macos2], "--check")
        check("--check exits 0 when only the header's commit and date differ", moved.returncode == 0,
              moved.stdout + moved.stderr)
        committed = open(out).read()
        check("--check leaves the committed file untouched", committed == text)
        one = run(root, out, [macos], "--check")
        check("--check on one platform's report differs from a file made from two", one.returncode == 1,
              one.stdout + one.stderr)
        body_at = committed.index("| supported", committed.index("\n## "))
        flipped = committed[:body_at + 2] + ("U" if committed[body_at + 2] != "U" else "u") + committed[body_at + 3:]
        write(out, flipped)
        p = run(root, out, [linux, macos], "--check")
        check("--check exits 1 on a one-byte difference in the rows", p.returncode == 1, p.stdout + p.stderr)
        head_end = committed.index("\n## ")
        edited = committed[:head_end].replace("2027-01-02", "2027-12-31") + committed[head_end:]
        check("the header edit changes the header", edited != committed)
        write(out, edited)
        p = run(root, out, [linux, macos], "--check")
        check("--check ignores a header that differs only in date", p.returncode == 0, p.stdout + p.stderr)
        write(out, committed)

        # A local report whose commit is not in the history.
        write(os.path.join(root, "tests", "report-local.json"),
              report("macos-arm64", "1" * 40, "2027-01-01", [("suite/local.py", "pass")], local=True))
        commit_all(root, env, "local report from a commit not in this history")
        fresh = os.path.join(tmp, "fresh.md")
        p = run(root, fresh, [linux, macos])
        check("a missing local report commit exits 2", p.returncode == 2, "exit %d" % p.returncode)
        check("the error names the missing commit", "1" * 12 in p.stderr, p.stderr)
        check("no file is written when the commit is missing, so no row lapses", not os.path.exists(fresh))
        p = run(root, out, [linux, macos], "--check")
        check("--check also exits 2 when the commit is missing", p.returncode == 2, p.stdout + p.stderr)

    if FAILURES:
        print("%d failing" % len(FAILURES))
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
