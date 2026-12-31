#!/usr/bin/env python3
"""The code registry in Blood agrees with the contracts' registry.md files (FR-02, FR-08.6; research R14).

Parses the error, stderr-only, warning and finding tables of
specs/001-analyse-plain-log/contracts/registry.md, and the comparison-reason,
delta-reason, finding and USAGE tables slice 003 adds in
specs/003-findings-and-diff/contracts/registry.md (spec CMP-04, CMP-06,
FND-04, CMP-11), and the `CodeInfo` and `USAGE_MESSAGES` rows of
report/registry.blood, and fails on any difference in code, effect, exit,
location or message. Slice 002 adds rows in
specs/002-rolling-and-compressed/contracts/registry.md (spec SRC-04): its new
errors and warnings, and the new messages of widened codes, must appear in
001a's file unchanged, which stays the one registry. Other suites import
`registry_codes()` to assert that every code Bloodpipe emits is registered.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

REGISTRY_MD = os.path.join(harness.CONTRACTS, "registry.md")
REGISTRY_003_MD = os.path.join(harness.CONTRACTS_003, "registry.md")
REGISTRY_BLOOD = os.path.join(harness.ROOT, "report", "registry.blood")
REGISTRY_002 = os.path.join(harness.ROOT, "specs", "002-rolling-and-compressed", "contracts", "registry.md")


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
                located = {"Yes": True, "No": False, "Segment": True}[cells[2]]
                rows[code] = (effect, 4 if effect == "partial" else 0, located, _tick(cells[3]))
            elif section == "Findings" and len(cells) == 3:
                rows[code] = ("finding", 0, False, "")
    rows.update(contract_003())
    return rows


def contract_003():
    """The codes slice 003 adds: comparison reasons, delta reasons and findings."""
    rows = {}
    section = None
    with open(REGISTRY_003_MD, encoding="utf-8") as f:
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
            if section == "Comparison reasons" and len(cells) == 4:
                effect = {"Yes": "changing", "No": "reason"}[cells[1]]
                rows[code] = (effect, 0, False, _tick(cells[3]))
            elif section == "Delta reasons" and len(cells) == 4:
                rows[code] = ("delta", 0, False, _tick(cells[3]))
            elif section == "Findings" and len(cells) == 3:
                rows[code] = ("finding", 0, False, "")
    return rows


def usage_contract():
    """command -> USAGE message, from slice 003's registry.md."""
    rows = {}
    section = None
    with open(REGISTRY_003_MD, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section == "`USAGE` message" and line.startswith("|"):
                cells = _cells(line)
                command = _tick(cells[0])
                if command in ("analyse", "diff") and len(cells) == 2:
                    rows[command] = _tick(cells[1])
    return rows


USAGE_ROW = re.compile(r'\("(?P<command>[a-z]+)", "(?P<message>[^"]*)"\)')


def usage_blood():
    """command -> USAGE message, from report/registry.blood's USAGE_MESSAGES."""
    rows = {}
    inside = False
    with open(REGISTRY_BLOOD, encoding="utf-8") as f:
        for line in f:
            if line.startswith("pub const USAGE_MESSAGES"):
                inside = True
                continue
            if inside and line.startswith("]"):
                break
            m = USAGE_ROW.search(line) if inside else None
            if m:
                rows[m.group("command")] = m.group("message")
    return rows


ROW = re.compile(
    r'CodeInfo \{ code: \.(?P<variant>\w+), name: "(?P<name>[A-Z0-9_]+)", '
    r'effect: \.(?P<effect>\w+), exit: (?P<exit>\d+), located: (?P<located>true|false), '
    r'message: "(?P<message>[^"]*)" \}')


def blood():
    """code -> (effect, exit, located, message) from report/registry.blood."""
    rows = {}
    effects = {"Fatal": "fatal", "Partial": "partial", "Info": "info",
               "StderrOnly": "stderr", "Finding": "finding", "Reason": "reason",
               "ChangingReason": "changing", "DeltaReason": "delta"}
    with open(REGISTRY_BLOOD, encoding="utf-8") as f:
        for line in f:
            m = ROW.search(line)
            if m:
                if m.group("name") in rows:
                    raise SystemExit("registry.blood lists %s twice" % m.group("name"))
                rows[m.group("name")] = (effects[m.group("effect")], int(m.group("exit")),
                                         m.group("located") == "true", m.group("message"))
    return rows


def contract_002():
    """Slice 002's additions: code -> (effect, exit, located, message), with
    message None for a widened code whose message is unchanged."""
    rows = {}
    section = None
    with open(REGISTRY_002, encoding="utf-8") as f:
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
                rows[code] = ("fatal", int(cells[1]), False, _tick(cells[3]))
            elif section == "Errors" and len(cells) == 2:
                m = re.search(r"New message: `(.*?)`|Message: `(.*?)`", cells[1])
                rows[code] = ("widened", None, None, (m.group(1) or m.group(2)) if m else None)
            elif section == "Warnings" and len(cells) == 4:
                rows[code] = ({"Partial": "partial", "Info": "info"}[cells[1]],
                              4 if cells[1] == "Partial" else 0, True, _tick(cells[3]))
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
    added = contract_002()
    suite.check("002 registry.md parsed", len(added) >= 14, "only %d rows parsed" % len(added))
    for code, (effect, exit_code, located, message) in sorted(added.items()):
        have = want.get(code)
        if effect == "widened":
            suite.check("002 widened code %s is in 001a's registry" % code, have is not None, code)
            if have is not None and message is not None:
                suite.equal("002 message of %s" % code, have[3], message)
        else:
            suite.equal("002 code %s" % code, have, (effect, exit_code, located, message))
    for code in sorted(set(want) | set(got)):
        suite.equal("code %s" % code, got.get(code), want.get(code))
    for code, (_, _, _, message) in got.items():
        suite.check("message of %s is printable ASCII" % code,
                    all(0x20 <= ord(c) < 0x7F for c in message) and len(message) <= 200, message)
    usage_want = usage_contract()
    suite.check("slice 003 USAGE table parsed", set(usage_want) == {"analyse", "diff"}, usage_want)
    suite.equal("USAGE messages by command", usage_blood(), usage_want)
    suite.equal("analyse USAGE is the registry row's message", usage_want.get("analyse"),
                want.get("USAGE", (None, None, None, None))[3])
    for code in ("WORKLOAD_UNVERIFIED", "INPUT_BYTES_CHANGED", "INPUT_UNKNOWN", "VERSION_CHANGED",
                 "VERSION_UNKNOWN", "SOURCE_CHANGED", "SETTINGS_CHANGED", "PARTIAL_INPUT",
                 "MISSING_METRIC", "UNTIMED_INTERVALS", "ZERO_BASELINE", "SHUFFLE_READ_TAIL"):
        suite.check("slice 003 code %s parsed" % code, code in want, code)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
