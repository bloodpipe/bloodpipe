# T10: job outcomes.
"$BLOODPIPE" analyse "$LOG" --json | jq -c '{answer:{jobs_succeeded:.result.jobs.succeeded, jobs_failed:.result.jobs.failed}}'
