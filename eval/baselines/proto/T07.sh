# T07: stages with more than one attempt, and failed stage attempts.
"$PROTO" analyse "$LOG" --json --top 100 --fields stages | jq -c '.result.stages as $s | {answer:{retried_stage_ids:([$s[] | select((.attempt_id|tonumber)>0) | .stage_id|tonumber]|unique), failed_stage_attempts:([$s[] | select(.outcome=="failed")]|length)}}'
