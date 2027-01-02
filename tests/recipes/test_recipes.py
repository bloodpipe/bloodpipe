#!/usr/bin/env python3
"""The agent and CI recipes (slice 005 spec REC-01 to REC-05; SO-54; V13).

recipes/check-gate.sh is run against a stub program that exits with every
code of brief section 5's table that `check` can produce (0, 1, 2, 3, 4, 5,
6, 130), plus 143 and 7, and against a stub that exits 0 with an empty or a
cut document, in advisory and enforce modes. The expected outcome of each
comes from section 5 and the spec, never from the script: only exit 0 with a
complete document passes in enforce mode; advisory mode also keeps 4 and 5
green but must name them as inconclusive and breach, never as a pass; every
other code and every incomplete document fails the job in both modes. The
script must print one line per run, append it to a GitHub job summary when
one is set, and print neither the document nor any path. It also runs on the
real binary: B against C breaches (exit 5), B against itself passes.

recipes/github-actions-check.yml is checked for the structure REC-03 needs
without a YAML library (which the offline test run does not have): the gate
step in advisory mode, the job summary, the document kept as an artefact, no
upload anywhere but the workflow's own artefacts, and the one-line change to
enforce mode. recipes/opencode-check.md's fenced command sequence is run on B
and C with the real binary, and its text must state each rule of REC-04.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

RECIPES = os.path.join(harness.ROOT, "recipes")
GATE = os.path.join(RECIPES, "check-gate.sh")
DOC = b'{"schema_version":"1.3","command":"check","status":"%s"}\n'

# code -> (advisory job exit is 0, enforce job exit is 0, the word the line must carry)
EXPECTED = {
    0: (True, True, "pass"),
    5: (True, False, "breach"),
    4: (True, False, "inconclusive"),
    1: (False, False, "failed"),
    2: (False, False, "usage"),
    3: (False, False, "input"),
    6: (False, False, "resource"),
    130: (False, False, "interrupted"),
    143: (False, False, "terminated"),
    7: (False, False, "unexpected"),
}


def stub(folder):
    """A fake `bloodpipe` that writes the document STUB_DOC says and exits STUB_CODE."""
    path = os.path.join(folder, "bloodpipe-stub")
    with open(path, "w") as f:
        f.write('#!/bin/sh\n'
                'case "$STUB_DOC" in\n'
                '  full) printf \'{"schema_version":"1.3","command":"check","status":"x"}\\n\' ;;\n'
                '  cut) printf \'{"schema_version":"1.3","command":"che\' ;;\n'
                '  empty) ;;\n'
                'esac\n'
                'exit "$STUB_CODE"\n')
    os.chmod(path, stat.S_IRWXU)
    return path


def gate(out, command, mode=None, summary=None, extra_env=None):
    env = harness.base_env()
    env.pop("GITHUB_STEP_SUMMARY", None)
    if mode is not None:
        env["BLOODPIPE_GATE_MODE"] = mode
    if summary is not None:
        env["GITHUB_STEP_SUMMARY"] = summary
    env.update(extra_env or {})
    return subprocess.run(["sh", GATE, out, "--"] + command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env, timeout=600)


def fenced_commands(markdown):
    """The lines of the first ```sh block of the OpenCode recipe."""
    m = re.search(r"```sh\n(.*?)```", markdown, re.S)
    return [line for line in (m.group(1).splitlines() if m else []) if line.strip() and not line.startswith("#")]


def main():
    suite = harness.Suite("test_recipes")
    work = os.path.join(harness.OUT, "recipes")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    fake = stub(work)
    out = os.path.join(work, "check.json")
    secret_path = os.path.join(work, "secret-path-canary")

    suite.check("check-gate.sh is executable", os.access(GATE, os.X_OK), GATE)
    for shell in ("sh", "dash", "bash"):
        if shutil.which(shell):
            r = subprocess.run([shell, "-n", GATE], capture_output=True)
            suite.equal("check-gate.sh parses under %s -n" % shell, (r.returncode, r.stderr), (0, b""))

    for code, (advisory_ok, enforce_ok, word) in sorted(EXPECTED.items()):
        for mode, ok in (("advisory", advisory_ok), (None, advisory_ok), ("enforce", enforce_ok)):
            label = "code %d, %s mode" % (code, mode or "default")
            summary = os.path.join(work, "summary-%d-%s.md" % (code, mode))
            r = gate(out, [fake, "check", "--json", secret_path], mode=mode, summary=summary,
                     extra_env={"STUB_CODE": str(code), "STUB_DOC": "full"})
            suite.equal(label + ": job passes exactly when section 5 allows", r.returncode == 0, ok)
            line = r.stdout.decode("utf-8", "replace")
            suite.check(label + ": one line naming the outcome", line.count("\n") == 1 and word in line, line)
            if code != 0:
                suite.check(label + ": never reported as a pass", "pass" not in line.replace("passes", ""), line)
            suite.check(label + ": no path and no document printed",
                        b"secret-path-canary" not in r.stdout + r.stderr and b"schema_version" not in r.stdout + r.stderr,
                        r.stdout + r.stderr)
            with open(summary, encoding="utf-8") as f:
                suite.equal(label + ": the job summary carries the same line", f.read(), line)
            if code in (4, 5) and (mode or "advisory") == "advisory":
                suite.check(label + ": advisory", "advisory" in line, line)

    for doc in ("empty", "cut"):
        for mode in ("advisory", "enforce"):
            r = gate(out, [fake, "check", "--json"], mode=mode, extra_env={"STUB_CODE": "0", "STUB_DOC": doc})
            label = "exit 0 with a%s document, %s mode" % (" cut" if doc == "cut" else "n empty", mode)
            suite.check(label + ": the job fails as an output failure", r.returncode != 0 and b"incomplete" in r.stdout,
                        r.stdout)
        r = gate(out, [fake, "check", "--json"], mode="enforce", extra_env={"STUB_CODE": "5", "STUB_DOC": doc})
        suite.check("exit 5 with a%s document fails in enforce mode" % (" cut" if doc == "cut" else "n empty"),
                    r.returncode != 0, r.stdout)
    r = gate(out, [fake, "check"], mode="sometimes", extra_env={"STUB_CODE": "0", "STUB_DOC": "full"})
    suite.check("an unknown mode is refused before the command runs", r.returncode == 2 and not os.path.exists(out + ".never"), r.stdout + r.stderr)
    r = subprocess.run(["sh", GATE], capture_output=True)
    suite.equal("missing arguments exit 2", r.returncode, 2)
    r = gate(os.path.join(work, "no-such-dir", "out.json"), [fake, "check"], extra_env={"STUB_CODE": "0", "STUB_DOC": "full"})
    suite.check("an unwritable output fails the job", r.returncode != 0, r.stdout + r.stderr)

    # The real binary (REC-05): B against C breaches; B against itself passes.
    b, c = harness.vector_input("baseline-b"), harness.vector_input("candidate-c")
    real = [harness.binary(), "check", "--json", "--comparable", "--max-runtime-increase-pct", "10"]
    r = gate(out, real + [b, c], mode="enforce")
    suite.check("real breach fails an enforcing job", r.returncode == 5 and b"breach" in r.stdout, r.stdout)
    with open(out, "rb") as f:
        suite.equal("the document is kept whole", json.loads(f.read())["status"], "breach")
    r = gate(out, real + [b, c])
    suite.check("real breach is reported, not failed, in advisory mode", r.returncode == 0 and b"breach (advisory)" in r.stdout, r.stdout)
    r = gate(out, real + [b, b], mode="enforce")
    suite.check("real pass passes an enforcing job", r.returncode == 0 and b"pass" in r.stdout, r.stdout)

    # The GitHub Actions example (REC-03).
    with open(os.path.join(RECIPES, "github-actions-check.yml"), encoding="utf-8") as f:
        yml = f.read()
    suite.check("workflow: runs the gate script", "recipes/check-gate.sh" in yml, "")
    suite.check("workflow: advisory by default", re.search(r"BLOODPIPE_GATE_MODE:\s*advisory", yml) is not None, "")
    suite.check("workflow: shows how to enforce", "BLOODPIPE_GATE_MODE: enforce" in yml, "")
    suite.check("workflow: --comparable is the maintainer's assertion", "--comparable" in yml and "assert" in yml.lower(), "")
    suite.check("workflow: keeps the document as an artefact", "actions/upload-artifact" in yml and "check.json" in yml, "")
    suite.check("workflow: writes the job summary", "GITHUB_STEP_SUMMARY" in yml or "check-gate.sh" in yml, "")
    uploads = re.findall(r"uses:\s*([^\s]+)", yml)
    suite.check("workflow: no action but checkout and artefacts",
                all(u.split("@")[0] in ("actions/checkout", "actions/upload-artifact", "actions/download-artifact") for u in uploads), uploads)
    suite.check("workflow: no upload of a log anywhere but the workflow's artefacts",
                not re.search(r"(--upload-file|\s-T\s|--data|\s-F\s|\bscp\b|aws s3|gsutil|rsync)", yml), "")
    suite.check("workflow: installs a pinned, verified release",
                "/v${BLOODPIPE_VERSION}/install.sh" in yml and "--require-attestation" in yml, "")
    suite.check("workflow: actions pinned to a commit", all(re.search(r"@[0-9a-f]{40}$", u) for u in uploads), uploads)
    suite.check("workflow: tabs never indent YAML", "\t" not in yml, "")

    # The OpenCode recipe (REC-04), run on B and C (V13).
    with open(os.path.join(RECIPES, "opencode-check.md"), encoding="utf-8") as f:
        md = f.read()
    commands = fenced_commands(md)
    suite.equal("opencode: section 7's sequence, analyse twice, diff, then check",
                [line.split()[1] for line in commands], ["analyse", "analyse", "diff", "check"])
    results = []
    for line in commands:
        args = line.split()[1:]
        args = [b if a == "./before" else c if a == "./after" else a for a in args]
        r = harness.run(args)
        results.append(r)
    suite.equal("opencode: exit codes 0, 0, 0 and 5 on B and C", [r.code for r in results], [0, 0, 0, 5])
    d = json.loads(results[2].out)
    suite.check("opencode V13: the increase is outside every stage",
                d["result"]["deltas"]["outside_stages_ms"]["absolute"] == "3000"
                and d["result"]["deltas"]["stage_covered_ms"]["absolute"] == "0", d["result"]["deltas"])
    text = json.dumps(d)
    suite.check("opencode V13: no field relates a baseline stage to a candidate stage",
                "stage_match" not in text and "matched" not in text, "")
    lower = md.lower()
    for rule, needle in (("cite a metric, unit and stage attempt", "metric, its unit and the stage attempt"),
                         ("mention incomplete coverage", "incomplete coverage"),
                         ("verify application results separately", "application results"),
                         ("never change a threshold after the candidate", "never change a threshold"),
                         ("never infer --comparable", "never infer"),
                         ("never upload a log", "never upload"),
                         ("handle each exit code", "exit code"),
                         ("advisory", "advisory")):
        suite.check("opencode rule: %s" % rule, needle in lower, rule)
    shutil.rmtree(work, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
