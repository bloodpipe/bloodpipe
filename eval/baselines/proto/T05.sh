# T05: shuffle write and read deltas; a metric absent from metric_changes did not change.
"$PROTO" diff "$LOG_B" "$LOG_C" --summary --json | jq -c '.result.metric_changes as $m | {answer:{shuffle_write_delta_bytes:(($m.shuffle_write_bytes[0] // "0")|tonumber), shuffle_read_delta_bytes:(($m.shuffle_read_bytes[0] // "0")|tonumber)}}'
