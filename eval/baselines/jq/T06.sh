# T06: failed, killed and speculative task attempts.
#@discover
jq -r 'select(.Event=="SparkListenerTaskEnd") | .["Task End Reason"].Reason' "$LOG" | sort | uniq -c

jq -c -n '[inputs | select(.Event=="SparkListenerTaskEnd") | {r:.["Task End Reason"].Reason, sp:(.["Task Info"].Speculative//false)}]
 | {answer:{failed_task_attempts:(map(select(.r!="Success" and .r!="TaskKilled" and .r!="TaskCommitDenied" and .r!="Resubmitted"))|length),
   killed_task_attempts:(map(select(.r=="TaskKilled"))|length), speculative_task_attempts:(map(select(.sp))|length)}}' "$LOG"
