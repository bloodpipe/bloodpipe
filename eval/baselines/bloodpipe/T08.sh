# T08: is the log complete? Only status "complete" counts; partial (exit 4) and errors (exit 3) do not.
"$BLOODPIPE" analyse "$LOG" --json --summary | jq -c '{status, warning_counts:.result.warning_counts, answer:{complete:(.status=="complete")}}'
