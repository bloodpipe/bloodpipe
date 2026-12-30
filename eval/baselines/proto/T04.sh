# T04: inside or outside stages, from the change in stage-covered time (union of stage intervals).
"$PROTO" diff "$LOG_B" "$LOG_C" --summary --json | jq -c '.result as $r | ($r.runtime_ms.absolute|tonumber) as $dr | {answer:{runtime_delta_ms:$dr, location:(if $r.stage_covered_ms.change >= 0.5*$dr then "inside_stages" else "outside_stages" end)}}'
