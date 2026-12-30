#!/bin/sh
# Creates the gitignored .venv for the schema suite and installs the
# hash-pinned test-harness dependencies (research R11). This is the only test
# step that uses the network; the test run itself is offline.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
python3 -m venv "$root/.venv"
"$root/.venv/bin/python" -m pip install --quiet --disable-pip-version-check \
    --require-hashes --only-binary :all: -r "$root/tests/requirements.txt"
"$root/.venv/bin/python" -I -c 'import importlib.metadata as m, jsonschema; print("jsonschema", m.version("jsonschema"))'
