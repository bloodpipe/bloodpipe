#!/usr/bin/env python3
"""The code registry in Blood agrees with every feature's contracts/registry.md (FR-02, FR-08.6; research R14).

Parses 001a's registry (errors, stderr-only, warnings, findings), slice
003's (comparison reasons, delta reasons, findings and the USAGE table; spec
CMP-04, CMP-06, FND-04, CMP-11), 001b's 001c's and, when present, slice 006's: their
"Errors" or "Codes added" tables add codes; their "Additional kinds and
messages for existing codes" tables add rows keyed by (Code, Command, Phase),
which may only repeat a code defined elsewhere, only for the feature's own
command (`api` for 001b, `serve` for 001c), each key once; their "Codes used
as defined elsewhere" tables are references that must resolve. Then compares
the codes with the `CodeInfo` rows of report/registry.blood, the USAGE
messages with its `USAGE_MESSAGES`, and the command rows with its
`CommandRow` rows. A feature whose command has no row in
report/registry.blood yet (001c before it is implemented) is reported as
pending, not compared. Slice 002 adds rows in
specs/002-rolling-and-compressed/contracts/registry.md (spec SRC-04): its new
errors and warnings, and the new messages of widened codes, must appear in
001a's file unchanged, which stays the one registry for analyse. Slice 011
adds its efficiency reasons in specs/011-efficiency/contracts/registry.md;
its row for `MISSING_METRIC` reuses slice 003's code and is not a new one.
Other suites import `registry_codes()` to assert that
every code Bloodpipe emits is registered.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

REGISTRY_MD = os.path.join(harness.CONTRACTS, "registry.md")
REGISTRY_002 = os.path.join(harness.ROOT, "specs", "002-rolling-and-compressed", "contracts", "registry.md")
SPECS = os.path.join(harness.ROOT, "specs")
# (feature, command, file): the features that add to the registry.
FEATURES = [
    ("001b", "api", os.path.join(SPECS, "001b-api", "contracts", "registry.md")),
    ("001c", "serve", os.path.join(SPECS, "001c-serve", "contracts", "registry.md")),
    ("006", "tui", os.path.join(SPECS, "006-tui", "contracts", "registry.md")),
]
REGISTRY_003_MD = os.path.join(harness.CONTRACTS_003, "registry.md")
REGISTRY_005_MD = os.path.join(harness.CONTRACTS_005, "registry.md")
REGISTRY_011_MD = os.path.join(SPECS, "011-efficiency", "contracts", "registry.md")
REGISTRY_BLOOD = os.path.join(harness.ROOT, "report", "registry.blood")


def _cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def _tick(cell):
    m = re.match(r"`(.*?)`", cell)
    return m.group(1) if m else None


def contract(path=REGISTRY_MD):
    """code -> (effect, exit, located, message) from one registry file, by section."""
    rows = {}
    section = None
    with open(path, encoding="utf-8") as f:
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
            if section in ("Errors", "Codes added") and len(cells) == 4 and cells[1].isdigit():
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
    return rows


def base_contract():
    """The codes every command shares: 001a's, slice 003's, slice 011's and slice 005's."""
    rows = contract()
    rows.update(contract_003())
    rows.update(contract_011(rows))
    rows.update(contract_005())
    return rows


def contract_011(earlier):
    """The efficiency reasons slice 011 adds; a code defined earlier (MISSING_METRIC) keeps its row."""
    rows = {}
    section = None
    with open(REGISTRY_011_MD, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section != "Efficiency reasons" or not line.startswith("|"):
                continue
            cells = _cells(line)
            code = _tick(cells[0]) if cells else None
            if code is None or not re.fullmatch(r"[A-Z][A-Z0-9_]*", code) or len(cells) != 4:
                continue
            if code in earlier:
                continue
            rows[code] = ("efficiency", 0, False, _tick(cells[3]))
    return rows


def contract_005():
    """The codes slice 005 adds: the policy reasons (spec POL-05)."""
    rows = {}
    section = None
    with open(REGISTRY_005_MD, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section != "Policy reasons" or not line.startswith("|"):
                continue
            cells = _cells(line)
            code = _tick(cells[0]) if cells else None
            if code and re.fullmatch(r"[A-Z][A-Z0-9_]*", code) and len(cells) == 4 and cells[1] == "PolicyReason":
                rows[code] = ("policy", 0, False, _tick(cells[3]))
    return rows


def status_contract():
    """status -> exit from slice 005's "Status" table."""
    rows = {}
    section = None
    with open(REGISTRY_005_MD, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section == "Status" and line.startswith("|"):
                cells = _cells(line)
                if _tick(cells[0]) and cells[1].isdigit():
                    rows[_tick(cells[0])] = int(cells[1])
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
    """command -> USAGE message, from slice 003's registry.md and slice 005's row."""
    rows = {}
    for path in (REGISTRY_003_MD, REGISTRY_005_MD):
        section = None
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("## "):
                    section = line[3:].strip()
                    continue
                if section == "`USAGE` message" and line.startswith("|"):
                    cells = _cells(line)
                    command = _tick(cells[0])
                    if command in ("analyse", "diff", "api", "serve", "check", "tui", "demo") and len(cells) == 2:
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
               "ChangingReason": "changing", "DeltaReason": "delta",
               "EfficiencyReason": "efficiency", "PolicyReason": "policy"}
    with open(REGISTRY_BLOOD, encoding="utf-8") as f:
        for line in f:
            m = ROW.search(line)
            if m:
                if m.group("name") in rows:
                    raise SystemExit("registry.blood lists %s twice" % m.group("name"))
                rows[m.group("name")] = (effects[m.group("effect")], int(m.group("exit")),
                                         m.group("located") == "true", m.group("message"))
    return rows


def command_rows(path):
    """(code, command, phase) -> (kind, exit, message), in file order, with repeats."""
    rows = []
    section = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section != "Additional kinds and messages for existing codes" or not line.startswith("|"):
                continue
            cells = _cells(line)
            code = _tick(cells[0]) if cells else None
            if code is None or len(cells) != 6 or not cells[4].isdigit():
                continue
            kind = "Answer failure" if cells[3].startswith("Answer failure") else "Error"
            rows.append(((code, _tick(cells[1]), cells[2]), (kind, int(cells[4]), _tick(cells[5]))))
    return rows


def references(path):
    """Every code named in a "Codes used as defined elsewhere" table."""
    out = []
    section = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            if section == "Codes used as defined elsewhere" and line.startswith("|"):
                cells = _cells(line)
                out.extend(c for c in re.findall(r"`([A-Z][A-Z0-9_]*)`", cells[0]))
    return out


CMD_ROW = re.compile(
    r'CommandRow \{ code: \.(?P<variant>\w+), command: "(?P<command>\w+)", phase: "(?P<phase>\w+)", '
    r'kind: "(?P<kind>[^"]+)", exit: (?P<exit>\d+), message: "(?P<message>[^"]*)" \}')
VARIANT_ROW = re.compile(r'CodeInfo \{ code: \.(?P<variant>\w+), name: "(?P<name>[A-Z0-9_]+)"')


def blood_command_rows():
    """(code, command, phase) -> (kind, exit, message) from report/registry.blood."""
    names, rows = {}, {}
    with open(REGISTRY_BLOOD, encoding="utf-8") as f:
        text = f.read()
    for m in VARIANT_ROW.finditer(text):
        names[m.group("variant")] = m.group("name")
    for m in CMD_ROW.finditer(text):
        key = (names.get(m.group("variant"), "?" + m.group("variant")), m.group("command"), m.group("phase"))
        if key in rows:
            raise SystemExit("registry.blood lists %s twice" % (key,))
        rows[key] = (m.group("kind"), int(m.group("exit")), m.group("message"))
    return rows


def present_features():
    return [(f, c, p) for f, c, p in FEATURES if os.path.exists(p)]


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
    """Every code in the registry files: the closed list for this build."""
    codes = set(base_contract())
    for _, _, path in present_features():
        codes |= set(contract(path))
    return codes


def main():
    suite = harness.Suite("test_registry")
    base = base_contract()
    suite.check("registry.md parsed", len(base) >= 40, "only %d codes parsed" % len(base))
    if not os.path.exists(REGISTRY_BLOOD):
        suite.check("report/registry.blood exists", False, REGISTRY_BLOOD)
        return suite.finish()
    got = blood()
    added_002 = contract_002()
    suite.check("002 registry.md parsed", len(added_002) >= 14, "only %d rows parsed" % len(added_002))
    for code, (effect, exit_code, located, message) in sorted(added_002.items()):
        have = base.get(code)
        if effect == "widened":
            suite.check("002 widened code %s is in 001a's registry" % code, have is not None, code)
            if have is not None and message is not None:
                suite.equal("002 message of %s" % code, have[3], message)
        else:
            suite.equal("002 code %s" % code, have, (effect, exit_code, located, message))
    got_rows = blood_command_rows()
    implemented = {cmd for (_, cmd, _) in got_rows}
    want = dict(base)
    pending = {}
    all_codes = set(base)
    for feature, command, path in present_features():
        all_codes |= set(contract(path))
    seen_keys = {}
    # Slice 002's own (Code, Command, Phase) rows are for `api` and `serve`;
    # a row whose message is 001b's text, widened, names no new message.
    rows_002 = [(k, v) for k, v in command_rows(REGISTRY_002) if v[2] is not None]
    suite.check("002 command rows parsed", any(k[0] == "CORRUPT_STREAM" for k, _ in rows_002), rows_002)
    for feature, command, path in present_features():
        added = contract(path)
        for code in added:
            suite.check("%s adds %s, not a 001a or slice 003 code" % (feature, code), code not in base, path)
        rows = command_rows(path) + [(k, v) for k, v in rows_002 if k[1] == command]
        for key, value in rows:
            code, cmd, phase = key
            suite.check("%s row %s is for its own command" % (feature, key), cmd == command, path)
            suite.check("%s row %s repeats a code defined elsewhere" % (feature, key),
                        code in all_codes and code not in added, path)
            suite.check("%s row %s has a phase of load or answer" % (feature, key), phase in ("load", "answer"), path)
            suite.check("%s row %s appears once" % (feature, key), key not in seen_keys, seen_keys.get(key))
            seen_keys[key] = feature
        for ref in references(path):
            suite.check("%s reference %s resolves" % (feature, ref), ref in all_codes, path)
        if command in implemented or any(c in got for c in added):
            want.update(added)
            for key, value in rows:
                suite.equal("row %s" % (key,), got_rows.get(key), value)
            for key in got_rows:
                if key[1] == command:
                    suite.check("row %s is in %s" % (key, path), key in dict(rows), path)
        else:
            pending[feature] = (len(added), len(rows))
    for feature, (codes, rows) in sorted(pending.items()):
        print("pending %s: %d codes and %d command rows, not yet in report/registry.blood" % (feature, codes, rows))
    for code in sorted(set(want) | set(got)):
        suite.equal("code %s" % code, got.get(code), want.get(code))
    for key, (_, _, message) in got_rows.items():
        suite.check("message of %s is printable ASCII" % (key,),
                    all(0x20 <= ord(c) < 0x7F for c in message) and len(message) <= 200, message)
    for code, (_, _, _, message) in got.items():
        suite.check("message of %s is printable ASCII" % code,
                    all(0x20 <= ord(c) < 0x7F for c in message) and len(message) <= 200, message)
    usage_want = usage_contract()
    # 001c (task T009) adds `serve`'s row to slice 003's table, the one home of USAGE messages;
    # slice 006 (task T004) adds `tui`'s there too.
    suite.check("USAGE tables parsed (slices 003 and 005)",
                set(usage_want) == {"analyse", "diff", "api", "serve", "check", "tui", "demo"}, usage_want)
    suite.equal("USAGE messages by command", usage_blood(), usage_want)
    suite.equal("analyse USAGE is the registry row's message", usage_want.get("analyse"),
                want.get("USAGE", (None, None, None, None))[3])
    for key in got_rows:
        suite.check("USAGE for %s lives in USAGE_MESSAGES, not a command row" % key[1], key[0] != "USAGE", key)
    for code in ("WORKLOAD_UNVERIFIED", "INPUT_BYTES_CHANGED", "INPUT_UNKNOWN", "VERSION_CHANGED",
                 "VERSION_UNKNOWN", "SOURCE_CHANGED", "SETTINGS_CHANGED", "PARTIAL_INPUT",
                 "MISSING_METRIC", "UNTIMED_INTERVALS", "ZERO_BASELINE", "SHUFFLE_READ_TAIL"):
        suite.check("slice 003 code %s parsed" % code, code in want, code)
    for code in ("COMPARABLE_NOT_ASSERTED", "NO_SUCCESSFUL_JOB", "FAILED_JOB"):
        suite.check("slice 005 code %s parsed" % code, code in want, code)
    statuses = status_contract()
    suite.equal("slice 005 status table", statuses, {"breach": 5})
    with open(REGISTRY_BLOOD, encoding="utf-8") as f:
        text = f.read()
    for status, exit_code in statuses.items():
        name = status.capitalize()
        suite.check("Status.%s is named %s" % (name, status), '.%s => "%s"' % (name, status) in text, status)
        suite.check("Status.%s exits %d" % (name, exit_code),
                    re.search(r"\.%s => %d," % (name, exit_code), text) is not None, status)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
