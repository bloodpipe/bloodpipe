# T01: longest completed stage attempt and its standout metric.
#@discover
shs /applications | jq -c 'map({id, completed:.attempts[0].completed})'

L=$(shs "/applications/$APP/stages" | jq -c 'def ms: (.[0:19]+"Z"|fromdateiso8601)*1000 + (.[20:23]|tonumber); map(select(.completionTime!=null and .submissionTime!=null) | {s:.stageId, a:.attemptId, d:((.completionTime|ms)-(.submissionTime|ms))}) | max_by(.d)'); echo "$L"; shs "/applications/$APP/stages/$(echo "$L" | jq .s)/$(echo "$L" | jq .a)?details=true" | jq -c '([.tasks[] | select(.status=="SUCCESS") | .duration] | sort) as $d | ($d|length) as $n | (if $n==0 then null elif $n%2==1 then $d[($n-1)/2] else ($d[$n/2-1]+$d[$n/2])/2 end) as $med | {answer:{stage_id:.stageId, attempt_id:.attemptId, standout:(if .diskBytesSpilled>0 then "disk_spill" elif ($n>=8 and $med>0 and ($d|max)>=3*$med and ($d|max)-$med>=1000) then "long_task_tail" elif .numFailedTasks>0 then "failed_attempts" else "none" end)}}'
