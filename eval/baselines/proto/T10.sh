# T10: job outcomes.
"$PROTO" analyse "$LOG" --json --fields jobs | jq -c '{answer:{jobs_succeeded:.result.jobs.succeeded, jobs_failed:.result.jobs.failed}}'
