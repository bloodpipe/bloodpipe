# T06: failed, killed and speculative task attempts.
shs "/applications/$APP/stages?details=true" | jq -c '[.[] | .tasks[]] | {answer:{failed_task_attempts:(map(select(.status=="FAILED"))|length), killed_task_attempts:(map(select(.status=="KILLED"))|length), speculative_task_attempts:(map(select(.speculative))|length)}}'
