#!/bin/sh
# The final idle-machine session (slice 004 T036; research R51). The owner starts
# it with no agent, build, test or container running; see bench/final.py for the
# order and bench/README.md "The final session" for the method.
#
# Usage:
#   sh bench/final.sh --dry-run          check the machine and sample its load for ten minutes
#   sh bench/final.sh                    run the whole session
#   sh bench/final.sh --resume           continue a session split across idle periods
#   sh bench/final.sh --rehearsal ...    unpublished rehearsal while other work runs
set -eu
here=$(cd "$(dirname "$0")" && pwd)
# The harness's own process tree, which the idle gate's preflight ignores.
BLOODPIPE_HARNESS_ROOT=$$
export BLOODPIPE_HARNESS_ROOT
exec "${PYTHON:-python3}" -I "$here/final.py" "$@"
