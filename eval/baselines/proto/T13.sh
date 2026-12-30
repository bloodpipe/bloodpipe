# T13: spark.memory.fraction from the settings allowlist (null when unset).
"$PROTO" analyse "$LOG" --json --fields settings | jq -c '{answer:{"spark.memory.fraction":.result.settings["spark.memory.fraction"]}}'
