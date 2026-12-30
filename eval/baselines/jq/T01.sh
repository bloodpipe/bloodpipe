# T01: longest completed stage attempt and its standout metric.
#@discover
jq -c 'select(.Event=="SparkListenerStageCompleted") | .["Stage Info"] | keys' "$LOG" | head -n 1

jq -c -n '[inputs] as $e
 | ($e | map(select(.Event=="SparkListenerStageCompleted") | .["Stage Info"] | select(.["Completion Time"]!=null and .["Submission Time"]!=null)
     | {s:.["Stage ID"], a:(.["Stage Attempt ID"]//0), d:(.["Completion Time"]-.["Submission Time"])}) | max_by(.d)) as $L
 | ($e | map(select(.Event=="SparkListenerTaskEnd" and .["Stage ID"]==$L.s and (.["Stage Attempt ID"]//0)==$L.a))) as $T
 | ($T | map(.["Task Metrics"]["Disk Bytes Spilled"]//0) | add // 0) as $spill
 | ($T | map(select(.["Task End Reason"].Reason=="Success") | .["Task Info"] | .["Finish Time"]-.["Launch Time"]) | sort) as $d
 | ($d|length) as $n
 | (if $n==0 then null elif $n%2==1 then $d[($n-1)/2] else ($d[$n/2-1]+$d[$n/2])/2 end) as $med
 | ($T | map(.["Task End Reason"].Reason | select(.!="Success" and .!="TaskKilled" and .!="TaskCommitDenied" and .!="Resubmitted")) | length) as $failed
 | {answer:{stage_id:$L.s, attempt_id:$L.a, standout:(if $spill>0 then "disk_spill"
     elif ($n>=8 and $med>0 and ($d|max)>=3*$med and ($d|max)-$med>=1000) then "long_task_tail"
     elif $failed>0 then "failed_attempts" else "none" end)}}' "$LOG"
