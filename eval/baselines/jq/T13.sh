# T13: spark.memory.fraction from the environment update.
jq -c 'select(.Event=="SparkListenerEnvironmentUpdate") | {answer:{"spark.memory.fraction":.["Spark Properties"]["spark.memory.fraction"]}}' "$LOG"
