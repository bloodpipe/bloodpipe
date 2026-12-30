# T02: spill totals and the stages with disk spill (DISK_SPILL findings cover every stage).
"$PROTO" analyse "$LOG" --json | jq -c '.result as $r | {answer:{disk_spill_bytes:($r.metrics.disk_spill_bytes|tonumber? // null), memory_spill_bytes:($r.metrics.memory_spill_bytes|tonumber? // null), disk_spill_stage_ids:([$r.findings[] | select(.code=="DISK_SPILL") | .stage_id|tonumber] | unique)}}'
