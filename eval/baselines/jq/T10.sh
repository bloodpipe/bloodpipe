# T10: job outcomes.
jq -c -n '[inputs | select(.Event=="SparkListenerJobEnd") | .["Job Result"].Result] | {answer:{jobs_succeeded:(map(select(.=="JobSucceeded"))|length), jobs_failed:(map(select(.=="JobFailed"))|length)}}' "$LOG"
