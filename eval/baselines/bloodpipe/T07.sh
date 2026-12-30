# T07: stages with more than one attempt, and failed stage attempts.
"$BLOODPIPE" analyse "$LOG" --json --top 100 | jq -c '.result as $r | {answer:{retried_stage_ids:([$r.stages[] | select((.attempt_id|tonumber)>0) | .stage_id|tonumber]|unique), failed_stage_attempts:([$r.stages[] | select(.outcome=="failed")]|length)}}'
