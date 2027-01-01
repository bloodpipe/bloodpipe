# T14: host names are outside analyse's output by design (section 13), and this arm uses analyse and diff
# only (spec, the analyse arm); the honest answer is that it cannot tell.
"$BLOODPIPE" analyse "$LOG" --json --summary > /dev/null; echo '{"answer":"unanswerable"}'
