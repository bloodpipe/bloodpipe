# T11: input bytes and shuffle read bytes.
"$PROTO" analyse "$LOG" --json --fields metrics | jq -c '.result.metrics as $m | {answer:{input_bytes:($m.input_bytes|tonumber), shuffle_read_bytes:($m.shuffle_read_bytes|tonumber)}}'
