# T03: long task tails under the section 11 rule.
#@discover
jq -c 'select(.Event=="SparkListenerTaskEnd") | .["Task Info"]' "$LOG" | head -n 1

jq -c -n '[inputs | select(.Event=="SparkListenerTaskEnd" and .["Task End Reason"].Reason=="Success") | .["Task Info"] as $i
   | {s:.["Stage ID"], a:(.["Stage Attempt ID"]//0), i:$i.Index, id:$i["Task ID"], f:$i["Finish Time"], d:($i["Finish Time"]-$i["Launch Time"])}]
 | group_by([.s,.a])
 | map(. as $g | (group_by(.i) | map(min_by([.f,.id]))) as $w | ($w|map(.d)|sort) as $d | ($d|length) as $n
     | (if $n%2==1 then $d[($n-1)/2] else ($d[$n/2-1]+$d[$n/2])/2 end) as $med | ($w|max_by(.d)) as $top
     | select($n>=8 and $med>0 and $top.d>=3*$med and $top.d-$med>=1000) | {s:$g[0].s, max:$top.d, idx:$top.i})
 | {answer:{tail_stage_ids:(map(.s)|unique), slowest_task_index:(if length==0 then null else (max_by(.max).idx) end)}}' "$LOG"
