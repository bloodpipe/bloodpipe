# T06: failed, killed and speculative task attempts.
"$PROTO" analyse "$LOG" --json --fields tasks | jq -c '.result.tasks as $t | {answer:{failed_task_attempts:$t.failed, killed_task_attempts:$t.killed, speculative_task_attempts:$t.speculative}}'
