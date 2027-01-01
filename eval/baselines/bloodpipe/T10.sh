# T10: job outcomes, from the summary.
"$BLOODPIPE" analyse "$LOG" --json --summary | jq -c '{status, answer:{jobs_succeeded:.result.jobs.succeeded, jobs_failed:.result.jobs.failed}}'
