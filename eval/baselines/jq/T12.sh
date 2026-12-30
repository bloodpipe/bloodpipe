# T12: the job group that submitted the longest stage attempt.
#@discover
jq -c 'select(.Event=="SparkListenerJobStart") | .Properties | keys' "$LOG" | head -n 1

jq -c -n '[inputs] | (map(select(.Event=="SparkListenerStageCompleted") | .["Stage Info"] | select(.["Completion Time"]!=null and .["Submission Time"]!=null) | {s:.["Stage ID"], d:(.["Completion Time"]-.["Submission Time"])}) | max_by(.d).s) as $s
 | {answer:{job_group:(map(select(.Event=="SparkListenerJobStart" and any(.["Stage IDs"][]; .==$s)))[0].Properties["spark.jobGroup.id"])}}' "$LOG"
