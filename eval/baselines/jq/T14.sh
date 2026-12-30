# T14: hosts of killed task attempts.
jq -c -n '[inputs | select(.Event=="SparkListenerTaskEnd" and .["Task End Reason"].Reason=="TaskKilled") | .["Task Info"].Host] | {answer:{killed_attempt_hosts:unique}}' "$LOG"
