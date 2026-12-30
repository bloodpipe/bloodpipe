# T05: shuffle write and read deltas between two runs.
"$BLOODPIPE" diff "$LOG_B" "$LOG_C" --json | jq -c '.result.deltas as $d | {answer:{shuffle_write_delta_bytes:($d.shuffle_write_bytes.absolute|tonumber), shuffle_read_delta_bytes:($d.shuffle_read_bytes.absolute|tonumber)}}'
