# T09: detectable differences between two runs, from the comparability reasons.
"$BLOODPIPE" diff "$LOG_B" "$LOG_C" --json --fields reasons | jq -c '.result.reasons as $x | {reasons:$x, answer:{changes:[(if ($x|index("INPUT_BYTES_CHANGED")) then "input_bytes" else empty end), (if ($x|index("VERSION_CHANGED")) then "spark_version" else empty end)]}}'
