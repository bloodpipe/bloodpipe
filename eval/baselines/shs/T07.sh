# T07: stages with more than one attempt, and failed stage attempts.
shs "/applications/$APP/stages" | jq -c '{answer:{retried_stage_ids:(map(select(.attemptId>0).stageId)|unique), failed_stage_attempts:(map(select(.status=="FAILED"))|length)}}'
