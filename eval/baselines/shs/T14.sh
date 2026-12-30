# T14: hosts of killed task attempts.
shs "/applications/$APP/stages?details=true" | jq -c '{answer:{killed_attempt_hosts:([.[] | .tasks[] | select(.status=="KILLED") | .host] | unique)}}'
