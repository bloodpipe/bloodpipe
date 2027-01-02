#!/bin/sh
# Runs a `bloodpipe check` command in CI and turns its exit code into a job
# outcome with no false pass (slice 005 spec REC-01, REC-02; brief sections 5
# and 7). POSIX sh; no other tool is needed.
#
# Usage:
#   recipes/check-gate.sh OUTPUT -- bloodpipe check --json [--comparable] --max-runtime-increase-pct P ... BASELINE CANDIDATE
#
# The document is written to OUTPUT, a file, never a pipe, so it is kept
# whole for the job's artefacts. The script prints one line naming the
# outcome and, under GitHub Actions, adds it to the job summary. It never
# prints the document or a path.
#
# BLOODPIPE_GATE_MODE chooses what fails the job:
#   advisory (default)  a pass, a breach or an inconclusive check keeps the job
#                       green; a breach or inconclusive check is named as one,
#                       never as a pass. Brief section 7 keeps the check
#                       advisory until run-to-run variance is known.
#   enforce             only a pass keeps the job green.
# In both modes an error (exit 1, 2, 3, 6, 130, 143 or any other code) fails
# the job, and so does a document that is empty or cut short, whatever the
# exit code: a gate that did not run must never look like one that passed.
#
# The job fails with bloodpipe's own exit code, or 1 for an incomplete document.

set -u

if [ "$#" -lt 3 ] || [ "$2" != "--" ]; then
  echo "usage: check-gate.sh OUTPUT -- COMMAND..." >&2
  exit 2
fi
output=$1
shift 2

mode=${BLOODPIPE_GATE_MODE:-advisory}
case "$mode" in
  advisory|enforce) ;;
  *) echo "check-gate.sh: BLOODPIPE_GATE_MODE must be advisory or enforce" >&2; exit 2 ;;
esac

report() {
  echo "$1"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    echo "$1" >> "$GITHUB_STEP_SUMMARY"
  fi
}

if ! : > "$output" 2>/dev/null; then
  report "bloodpipe check: failed: the output file cannot be written"
  exit 1
fi

"$@" > "$output"
code=$?

# A complete document is non-empty and ends with a line feed: Bloodpipe builds
# it in memory and writes it in one piece (brief section 5).
complete=no
if [ -s "$output" ] && [ "$(tail -c 1 "$output" | od -An -c | tr -d ' ')" = '\n' ]; then
  complete=yes
fi

case "$code" in
  0|4|5)
    if [ "$complete" != yes ]; then
      report "bloodpipe check: failed: exit $code with an incomplete document (output failure)"
      if [ "$code" = 0 ]; then exit 1; fi
      exit "$code"
    fi ;;
esac

case "$code" in
  0) report "bloodpipe check: pass"; exit 0 ;;
  5)
    if [ "$mode" = enforce ]; then
      report "bloodpipe check: breach (exit 5): a limit was exceeded"
      exit 5
    fi
    report "bloodpipe check: breach (advisory): a limit was exceeded; the job continues"
    exit 0 ;;
  4)
    if [ "$mode" = enforce ]; then
      report "bloodpipe check: inconclusive (exit 4): no verdict; see result.policy.reasons"
      exit 4
    fi
    report "bloodpipe check: inconclusive (advisory): no verdict; see result.policy.reasons"
    exit 0 ;;
  1) report "bloodpipe check: failed: internal or output failure (exit 1)" ;;
  2) report "bloodpipe check: failed: usage error or invalid limit (exit 2)" ;;
  3) report "bloodpipe check: failed: an input is unavailable, unsupported or refused (exit 3)" ;;
  6) report "bloodpipe check: failed: a resource ceiling was reached (exit 6)" ;;
  130) report "bloodpipe check: failed: interrupted (exit 130)" ;;
  143) report "bloodpipe check: failed: terminated (exit 143)" ;;
  *) report "bloodpipe check: failed: unexpected exit $code" ;;
esac
exit "$code"
