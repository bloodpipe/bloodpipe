#!/usr/bin/env python3
"""The code registry in Blood agrees with contracts/registry.md (FR-02, FR-08.6; research R14).

Parses the error, stderr-only, warning and finding tables of
specs/001-analyse-plain-log/contracts/registry.md and the `CodeInfo` rows of
report/registry.blood, and fails on any difference in code, effect, exit,
location or message. Other suites import `registry_codes()` to assert that
every code Bloodpipe emits is registered.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

REGISTRY_MD = os.path.join(harness.CONTRACTS, "registry.md")
REGISTRY_BLOOD = os.path.join(harness.ROOT, "report", "registry.blood")


def _cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def _tick(cell):
    m = re.match(r"`(.*?)`", cell)
    return m.group(1) if m else None


def contract():
    """code -> (effect, exit, located, message) from registry.md, by section."""
    rows = {}
    section = None
    with open(REGISTRY_MD, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if not line.startswith("|"):
                continue
            cells = _cells(line)
            code = _tick(cells[0]) if cells else None
            if code is None or not re.fullmatch(r"[A-Z][A-Z0-9_]*", code):
                continue
            if section == "Errors" and len(cells) == 4 and cells[1].isdigit():
                if cells[3].startswith("`bloodpipe: "):
                    text = _tick(cells[3])
                    message = text.split(": ", 2)[2]
                    rows[code] = ("stderr", int(cells[1]), False, message)
                else:
                    rows[code] = ("fatal", int(cells[1]), False, _tick(cells[3]))
            elif section == "Warnings" and len(cells) == 4:
                effect = {"Partial": "partial", "Info": "info"}[cells[1]]
                located = {"Yes": True, "No": False}[cells[2]]
                rows[code] = (effect, 4 if effect == "partial" else 0, located, _tick(cells[3]))
            elif section == "Findings" and len(cells) == 3:
                rows[code] = ("finding", 0, False, "")
    return rows


ROW = re.compile(
    r'CodeInfo \{ code: \.(?P<variant>\w+), name: "(?P<name>[A-Z0-9_]+)", '
    r'effect: \.(?P<effect>\w+), exit: (?P<exit>\d+), located: (?P<located>true|false), '
    r'message: "(?P<message>[^"]*)" \}')


def blood():
    """code -> (effect, exit, located, message) from report/registry.blood."""
    rows = {}
    effects = {"Fatal": "fatal", "Partial": "partial", "Info": "info",
               "StderrOnly": "stderr", "Finding": "finding"}
    with open(REGISTRY_BLOOD, encoding="utf-8") as f:
        for line in f:
            m = ROW.search(line)
            if m:
                if m.group("name") in rows:
                    raise SystemExit("registry.blood lists %s twice" % m.group("name"))
                rows[m.group("name")] = (effects[m.group("effect")], int(m.group("exit")),
                                         m.group("located") == "true", m.group("message"))
    return rows


def registry_codes():
    """Every code in contracts/registry.md: the closed list for this build."""
    return set(contract())


def main():
    suite = harness.Suite("test_registry")
    want = contract()
    suite.check("registry.md parsed", len(want) >= 40, "only %d codes parsed" % len(want))
    if not os.path.exists(REGISTRY_BLOOD):
        suite.check("report/registry.blood exists", False, REGISTRY_BLOOD)
        return suite.finish()
    got = blood()
    for code in sorted(set(want) | set(got)):
        suite.equal("code %s" % code, got.get(code), want.get(code))
    for code, (_, _, _, message) in got.items():
        suite.check("message of %s is printable ASCII" % code,
                    all(0x20 <= ord(c) < 0x7F for c in message) and len(message) <= 200, message)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
