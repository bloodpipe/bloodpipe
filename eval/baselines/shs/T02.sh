# T02: spill totals and the stages with disk spill.
shs "/applications/$APP/stages" | jq -c '{answer:{disk_spill_bytes:(map(.diskBytesSpilled)|add//0), memory_spill_bytes:(map(.memoryBytesSpilled)|add//0), disk_spill_stage_ids:(map(select(.diskBytesSpilled>0).stageId)|unique)}}'
