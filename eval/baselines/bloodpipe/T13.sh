# T13: spark.memory.fraction is one of analyse's allowlisted settings (schema 1.2), as written; null when absent.
"$BLOODPIPE" analyse "$LOG" --json --fields settings | jq -c '{answer:{"spark.memory.fraction":.result.settings["spark.memory.fraction"]}}'
