# T02: spill totals and the stages with disk spill.
#@discover
jq -c 'select(.Event=="SparkListenerTaskEnd") | .["Task Metrics"] | keys' "$LOG" | head -n 1

jq -c -n '[inputs | select(.Event=="SparkListenerTaskEnd") | {s:.["Stage ID"], d:(.["Task Metrics"]["Disk Bytes Spilled"]//0), m:(.["Task Metrics"]["Memory Bytes Spilled"]//0)}]
 | {answer:{disk_spill_bytes:(map(.d)|add//0), memory_spill_bytes:(map(.m)|add//0), disk_spill_stage_ids:(map(select(.d>0).s)|unique)}}' "$LOG"
