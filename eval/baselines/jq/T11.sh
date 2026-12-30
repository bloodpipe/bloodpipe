# T11: input bytes and shuffle read bytes.
jq -c -n '[inputs | select(.Event=="SparkListenerTaskEnd") | .["Task Metrics"]] | {answer:{input_bytes:(map(.["Input Metrics"]["Bytes Read"]//0)|add), shuffle_read_bytes:(map((.["Shuffle Read Metrics"]["Local Bytes Read"]//0)+(.["Shuffle Read Metrics"]["Remote Bytes Read"]//0))|add)}}' "$LOG"
