#!/usr/bin/env python3
"""Writes docs/compatibility.md, the compatibility matrix (slice 004 PUB-01 to PUB-03; research R52).

Nobody edits docs/compatibility.md by hand: this script is its only writer,
by the rules of specs/004-captures-scale-evaluation/contracts/
compatibility-matrix.md. It reads, under the source root, and nothing else:

* fixtures/spark/*/*/MANIFEST.json: each committed capture and its digests;
* fixtures/corpus.lock.json: the public corpus and its digests;
* goldens/shs-4.1.4/index.json and goldens/shs-3.5.10/index.json: the
  History Server's inputs, which also give the digests of local captures
  (fixtures/generated/) that no committed manifest lists;
* fixtures/reproduction.json: whether each capture reproduces;
* tools/compat/rows.json: the fixed rows;
* tests/report-local.json: the reviewed report of the local-only suites;
* the CI test reports given on the command line (tests/run.py --report),
  merged by test ID;
* the git history, for the lapse rule.

Rows. Each row of rows.json names a command, an input kind, fixture IDs,
oracle vectors (shown without a digest), test IDs as tests/run.py reports
them, the expected result (supported, partial or refused) and its code, and
optionally `derived`, how a test builds its input from the fixture. A
row that names a `reproduce` command rests on tests/report-local.json: its
tests count only from that report, and it reads untested once a product
source (every path except bench, eval, tools, docs, specs, goldens, fixtures,
tests, README.md and .github, as in task T057) differs between the local
report's commit and HEAD. Every other row counts its tests from the CI
reports; a test passes on each platform whose report passes it.

Result, in the contract's order: refused (expected refused and every test
passes); untested (a fixture missing from the sources, a test absent or
failed, a capture not reproduced, or a lapsed local row; the cause is
printed); partial (expected partial); supported. A capture is any
`fx1:VERSION/CASE` fixture, committed or generated, and reproduces when
fixtures/reproduction.json records it `reproduced`; a `#FILE` fixture (such
as the History Server's ZIP downloads) is derived and needs no record.

The header (everything before the first `## ` line) states the reports'
platforms, commits and dates and is the only part that varies with them.
--check regenerates the file in memory and compares everything after the
header with the committed file.

Exit status: 0 written or no drift; 1 drift (--check); 2 a usage or source
error, including a local report whose commit is not in the history.

Usage:
    python3 -I tools/compat/matrix.py [--root DIR] [--out PATH] [REPORT ...]
    python3 -I tools/compat/matrix.py --check [--root DIR] [--out PATH] REPORT ...

REPORT defaults to tests/report.json when writing. --root (default: this
repository) points every source at another tree, for tests on fixed sources;
--out (default: ROOT/docs/compatibility.md) is the file written or checked.
"""

import difflib
import glob
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

# Task T057's product-path filter: everything except these.
NOT_PRODUCT = ["bench", "eval", "tools", "docs", "specs", "goldens", "fixtures", "tests", "README.md", ".github"]
GOLDEN_INDEXES = ["goldens/shs-4.1.4/index.json", "goldens/shs-3.5.10/index.json"]
EXPECTED = ("supported", "partial", "refused")
SHORT = 12


class SourceError(Exception):
    pass


def load(path, what, required=True):
    if not os.path.exists(path):
        if required:
            raise SourceError("%s is missing: %s" % (what, path))
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise SourceError("%s cannot be read as JSON (%s): %s" % (what, e, path))


def set_digest(files):
    lines = "".join("%s  %s\n" % (f["sha256"], f["path"]) for f in sorted(files, key=lambda f: f["path"]))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


class Sources:
    def __init__(self, root):
        self.root = root
        self.manifests = {}
        for path in sorted(glob.glob(os.path.join(root, "fixtures", "spark", "*", "*", "MANIFEST.json"))):
            version = os.path.basename(os.path.dirname(os.path.dirname(path)))
            case = os.path.basename(os.path.dirname(path))
            self.manifests["%s/%s" % (version, case)] = load(path, "a capture manifest")
        self.lock = load(os.path.join(root, "fixtures", "corpus.lock.json"), "the corpus lock")
        self.golden_refs = {}
        for rel in GOLDEN_INDEXES:
            index = load(os.path.join(root, rel), "a golden index", required=False) or {}
            for entry in index.get("inputs", []):
                for ref in entry.get("refs", []):
                    self.golden_refs.setdefault(ref, entry)
        self.reproduction = {}
        rep = load(os.path.join(root, "fixtures", "reproduction.json"), "the reproduction record", required=False)
        records = rep if isinstance(rep, list) else (rep or {}).get("records", (rep or {}).get("cases", []))
        for r in records:
            self.reproduction[(r.get("version"), r.get("case"))] = r.get("outcome")

    def resolve(self, fid):
        """(digest, local, capture) for a fixture ID, or None when no source lists it."""
        if fid.startswith("fx1:"):
            key, _, member = fid[4:].partition("#")
            m = self.manifests.get(key)
            if m is not None:
                files = m.get("files", [])
                if member:
                    hits = [f for f in files if f.get("path") == member]
                    if not hits:
                        return None
                    digest = hits[0]["sha256"]
                else:
                    digest = files[0]["sha256"] if len(files) == 1 else set_digest(files)
                capture = tuple(key.split("/", 1)) if "layout" in m else None
                return digest, False, capture
        if fid.startswith("fetched:"):
            name, _, rest = fid[len("fetched:"):].partition("/")
            source = self.lock.get("sources", {}).get(name)
            if source is None:
                return None
            kind, _, path = rest.partition("/")
            for f in source.get("files", []):
                if kind == "files" and f.get("path") == path:
                    return f["sha256"], True, None
                if kind == "extracted" and path.startswith(f.get("path", "") + "/"):
                    inner = path[len(f["path"]) + 1:]
                    for m in f.get("members", []):
                        if m.get("name") == inner:
                            return m["sha256"], True, None
        entry = self.golden_refs.get(fid)
        if entry is not None and entry.get("input_sha256"):
            # A capture too large to commit (fixtures/generated/) is still a capture.
            capture = tuple(fid[4:].split("/", 1)) if fid.startswith("fx1:") and "#" not in fid else None
            return entry["input_sha256"], entry.get("location") == "local", capture
        return None


def read_report(path, what):
    rep = load(path, what)
    if not isinstance(rep, dict) or not isinstance(rep.get("suites"), list):
        raise SourceError("%s has no suites list: %s" % (what, path))
    for key in ("platform", "commit", "date"):
        if not isinstance(rep.get(key), str) or not rep[key]:
            raise SourceError("%s has no %s: %s" % (what, key, path))
    return rep


def merge(reports):
    """Test ID to {platform: pass or fail}, a failure on a platform winning over a pass."""
    merged = {}
    for rep in reports:
        for s in rep["suites"]:
            by = merged.setdefault(s.get("id"), {})
            ok = s.get("result") == "pass"
            by[rep["platform"]] = "pass" if ok and by.get(rep["platform"], "pass") == "pass" else "fail"
    return merged


def git(root, *args):
    try:
        return subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=120)
    except OSError as e:
        raise SourceError("git cannot run: %s" % e)


def lapsed(root, commit):
    """True when a product source differs between the local report's commit and HEAD."""
    if git(root, "cat-file", "-e", commit + "^{commit}").returncode != 0:
        raise SourceError(
            "the local report's commit %s is not in this clone's history; fetch the full history "
            "(for example actions/checkout with fetch-depth: 0) so the lapse rule can be applied" % commit)
    spec = ["."] + [":(exclude)%s" % p for p in NOT_PRODUCT]
    p = git(root, "diff", "--name-only", commit, "HEAD", "--", *spec)
    if p.returncode != 0:
        raise SourceError("git diff from %s to HEAD failed: %s" % (commit, p.stderr.strip()))
    return bool(p.stdout.strip())


def validate(rows):
    if not isinstance(rows, dict) or not isinstance(rows.get("rows"), list):
        raise SourceError("tools/compat/rows.json has no rows list")
    commands = rows.get("commands") or []
    seen = set()
    for r in rows["rows"]:
        rid = r.get("id")
        if not rid or rid in seen:
            raise SourceError("rows.json: a row has no ID or repeats one: %r" % rid)
        seen.add(rid)
        if r.get("command") not in commands:
            raise SourceError("rows.json: row %s names an unknown command %r" % (rid, r.get("command")))
        if r.get("expected") not in EXPECTED:
            raise SourceError("rows.json: row %s expects %r, not one of %s" % (rid, r.get("expected"),
                                                                              ", ".join(EXPECTED)))
        if r["expected"] == "refused" and not r.get("code"):
            raise SourceError("rows.json: refused row %s names no refusal code" % rid)
        for key in ("fixtures", "vectors", "tests"):
            if not isinstance(r.get(key, []), list):
                raise SourceError("rows.json: row %s: %s is not a list" % (rid, key))


def evaluate(row, sources, ci, local, local_lapsed):
    """The row's result, its causes and its platforms."""
    rid = row["id"]
    is_local = bool(row.get("reproduce"))
    fixture_causes = []
    reproduction_causes = []
    resolved = {}
    for fid in row.get("fixtures", []):
        hit = sources.resolve(fid)
        resolved[fid] = hit
        if hit is None:
            fixture_causes.append("fixture missing from the sources: %s" % fid)
            continue
        digest, fixture_local, capture = hit
        if fixture_local and not is_local:
            raise SourceError("rows.json: row %s rests on the local fixture %s but names no reproduce command"
                              % (rid, fid))
        if capture is not None and sources.reproduction.get(capture) != "reproduced":
            reproduction_causes.append("capture not reproduced: %s" % fid)
    if is_local and resolved and all(h is not None and not h[1] for h in resolved.values()):
        raise SourceError("rows.json: row %s names a reproduce command but none of its fixtures is local" % rid)

    test_causes = []
    tests = row.get("tests", [])
    if not tests:
        test_causes.append("no test covers this kind")
    if is_local:
        scope = local["merged"] if local else {}
        where = "the local report"
    else:
        scope = ci
        where = "the reports"
    platforms = None
    for t in tests:
        by = scope.get(t)
        if not by:
            test_causes.append("test absent from %s: %s" % (where, t))
            continue
        failed = sorted(p for p, res in by.items() if res != "pass")
        if failed:
            test_causes.append("test failed on %s: %s" % (", ".join(failed), t))
            continue
        passed = set(by)
        platforms = passed if platforms is None else platforms & passed
    if tests and not test_causes and not platforms:
        test_causes.append("no platform passed every test")
    if is_local and local_lapsed:
        test_causes.append("a product source changed since the local report's commit")

    if row["expected"] == "refused" and not test_causes:
        result, causes = "refused", []
    else:
        causes = fixture_causes + test_causes + reproduction_causes
        result = "untested" if causes else row["expected"]
    return result, causes, sorted(platforms or []), resolved


def cell(text):
    return text.replace("|", "\\|").replace("\n", " ")


def kind_text(row):
    spark = row.get("spark", "")
    head = "Spark " + spark if spark[:1].isdigit() else spark[:1].upper() + spark[1:]
    parts = [head, row.get("layout", ""), row.get("codec", ""), row.get("vendor", "")]
    if row.get("archive") == "zip":
        parts.append("ZIP")
    return ", ".join(p for p in parts if p)


def fixture_text(row, resolved):
    parts = []
    for fid in row.get("fixtures", []):
        hit = resolved.get(fid)
        parts.append("`%s` %s" % (fid, ("`%s`" % hit[0][:SHORT]) if hit else "(missing)"))
    for v in row.get("vectors", []):
        parts.append("vector `%s`" % v)
    text = "; ".join(parts) if parts else "none"
    if row.get("derived"):
        text += "; %s" % row["derived"]
    if row.get("reproduce"):
        text += "; local, reproduce with `%s`" % row["reproduce"]
    return text


def render(rows, sources, ci_reports, local, local_lapsed):
    ci = merge(ci_reports)
    lines = ["# Compatibility matrix", "",
             "Generated by `tools/compat/matrix.py`; do not edit by hand. The tables below depend only on the "
             "fixtures, the golden indexes, the reproduction record, `tools/compat/rows.json` and the test "
             "results; this header is the only part that changes with the reports' commits and dates.", "",
             "The test reports:", ""]
    for rep in sorted(ci_reports, key=lambda r: (r["platform"], r["commit"], r["date"])):
        lines.append("* %s: commit `%s`, %s." % (rep["platform"], rep["commit"][:SHORT], rep["date"]))
    if local:
        rep = local["report"]
        lines.append("* Local report (`tests/report-local.json`), %s: commit `%s`, %s."
                     % (rep["platform"], rep["commit"][:SHORT], rep["date"]))
    else:
        lines.append("* No local report (`tests/report-local.json`).")
    lines.append("")

    local_fixtures = {}
    for command in rows["commands"]:
        lines += ["## %s" % command, "",
                  "The `%s` rows:" % command, "",
                  "| Input kind | Fixture | Result | Code | Tests | Platforms |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for row in rows["rows"]:
            if row["command"] != command:
                continue
            result, causes, platforms, resolved = evaluate(row, sources, ci, local, local_lapsed)
            if row.get("reproduce"):
                for fid in row.get("fixtures", []):
                    local_fixtures.setdefault(fid, set()).add(row["reproduce"])
            label = result + (" (local)" if row.get("reproduce") else "")
            if causes:
                label += ": " + "; ".join(causes)
            if not platforms:
                plat = "none"
            elif len(platforms) == 1:
                plat = "%s only" % platforms[0]
            else:
                plat = ", ".join(platforms)
            tests = ", ".join("`%s`" % t for t in row.get("tests", [])) or "none"
            lines.append("| %s |" % " | ".join(cell(c) for c in (
                kind_text(row), fixture_text(row, resolved), label, row.get("code") or "", tests, plat)))
        lines.append("")

    lines += ["## Reading the results", "",
              "Each row's result is computed in this order:", "",
              "1. **refused**: the kind is unsupported, and its tests confirm the refusal code users see.",
              "2. **untested**: a fixture is missing from the manifests, the corpus lock or the golden indexes; "
              "a test is absent from the reports or failed; the capture did not reproduce; or the row rests on "
              "the local report and a product source changed after that report's commit. The causes follow "
              "the result.",
              "3. **partial**: the tests pass and the kind is expected to read partial, with the code shown.",
              "4. **supported**: otherwise.", "",
              "A row marked local rests on `tests/report-local.json` from the macOS reference host, and its "
              "fixture names the command that reproduces it. Platforms are those on which every test of the "
              "row passed; a row that passed on one platform only says so. Vectors are synthetic inputs under "
              "`oracle/vectors/` and carry no digest. A fixture digest is the file's SHA-256, or for a capture "
              "of several files the SHA-256 of its sorted `SHA-256  path` lines.", "",
              "## Out of scope", "",
              "These kinds are outside the tested matrix, each with its basis:", "",
              "| Kind | Basis |", "| --- | --- |"]
    for item in rows.get("out_of_scope", []):
        lines.append("| %s | %s |" % (cell(item.get("kind", "")), cell(item.get("basis", ""))))
    lines += ["", "## Local-only fixtures", ""]
    if local_fixtures:
        lines += ["These fixtures are fetched or generated, never committed; each command reproduces its fixture:",
                  "", "| Fixture | Command |", "| --- | --- |"]
        for fid in sorted(local_fixtures):
            lines.append("| `%s` | %s |" % (cell(fid), ", ".join("`%s`" % c for c in sorted(local_fixtures[fid]))))
    else:
        lines.append("No row rests on a local-only fixture.")
    return "\n".join(lines) + "\n"


def shown(path, root):
    rel = os.path.relpath(path, root)
    return path if rel.startswith("..") else rel


def body(text):
    at = text.find("\n## ")
    return text[at:] if at >= 0 else None


def parse(argv):
    opts = {"check": False, "root": REPO, "out": None, "reports": []}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--check":
            opts["check"] = True
        elif a in ("--root", "--out") and i + 1 < len(argv):
            i += 1
            opts[a[2:]] = argv[i]
        elif a.startswith("-"):
            return None
        else:
            opts["reports"].append(a)
        i += 1
    opts["root"] = os.path.abspath(opts["root"])
    if opts["out"] is None:
        opts["out"] = os.path.join(opts["root"], "docs", "compatibility.md")
    if not opts["reports"]:
        if opts["check"]:
            return None
        opts["reports"] = [os.path.join(opts["root"], "tests", "report.json")]
    return opts


def main(argv):
    opts = parse(argv)
    if opts is None:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    root = opts["root"]
    try:
        rows = load(os.path.join(root, "tools", "compat", "rows.json"), "the rows file")
        validate(rows)
        sources = Sources(root)
        ci_reports = [read_report(p, "a CI test report") for p in opts["reports"]]
        local = None
        local_lapsed = False
        rep = load(os.path.join(root, "tests", "report-local.json"), "the local report", required=False)
        if rep is not None:
            rep = read_report(os.path.join(root, "tests", "report-local.json"), "the local report")
            local = {"report": rep, "merged": merge([rep])}
            local_lapsed = lapsed(root, rep["commit"])
        text = render(rows, sources, ci_reports, local, local_lapsed)
    except SourceError as e:
        print("matrix.py: %s" % e, file=sys.stderr)
        return 2

    out = opts["out"]
    if opts["check"]:
        if not os.path.exists(out):
            print("matrix.py: the committed matrix is missing: %s" % out, file=sys.stderr)
            return 1
        with open(out, encoding="utf-8") as f:
            committed = f.read()
        want, have = body(text), body(committed)
        if want == have:
            print("matrix.py: %s matches its sources" % shown(out, root))
            return 0
        print("matrix.py: %s differs from its sources after the header; regenerate it with "
              "tools/compat/matrix.py" % shown(out, root))
        diff = difflib.unified_diff((have or "").splitlines(), want.splitlines(), "committed", "regenerated",
                                    lineterm="", n=0)
        for n, line in enumerate(diff):
            if n >= 60:
                print("...")
                break
            print(line)
        return 1

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, out)
    print("matrix.py: wrote %s" % shown(out, root))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
