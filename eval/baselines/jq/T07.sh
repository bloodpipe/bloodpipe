# T07: stages with more than one attempt, and failed stage attempts.
jq -c -n '[inputs | select(.Event=="SparkListenerStageCompleted") | .["Stage Info"] | {s:.["Stage ID"], a:(.["Stage Attempt ID"]//0), failed:(.["Failure Reason"]!=null)}]
 | {answer:{retried_stage_ids:(map(select(.a>0).s)|unique), failed_stage_attempts:(map(select(.failed))|length)}}' "$LOG"
