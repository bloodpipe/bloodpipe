# T06: failed, killed and speculative task attempts. Speculative flags exist only on retained successful slow tasks.
"$BLOODPIPE" analyse "$LOG" --json --top 100 | jq -c '.result as $r | {answer:{failed_task_attempts:$r.tasks.failed, killed_task_attempts:$r.tasks.killed, speculative_task_attempts:([$r.stages[].slowest_tasks[] | select(.speculative==true)]|length)}}'
