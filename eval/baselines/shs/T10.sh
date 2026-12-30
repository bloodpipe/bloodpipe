# T10: job outcomes.
shs "/applications/$APP/jobs" | jq -c '{answer:{jobs_succeeded:(map(select(.status=="SUCCEEDED"))|length), jobs_failed:(map(select(.status=="FAILED"))|length)}}'
