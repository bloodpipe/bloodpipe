# T08: is the log complete? Only status "complete" counts; partial (exit 4) and errors (exit 3) do not.
"$PROTO" analyse "$LOG" --json | jq -c '{status, warnings, answer:{complete:(.status=="complete")}}'
