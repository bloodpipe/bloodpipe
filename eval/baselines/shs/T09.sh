# T09: detectable differences between two runs.
for X in "$APP_B" "$APP_C"; do echo "{\"v\":$(shs "/applications/$X" | jq '.attempts[0].appSparkVersion'),\"i\":$(shs "/applications/$X/stages" | jq 'map(.inputBytes)|add')}"; done | jq -c -s '{per_run:., answer:{changes:[(if .[0].i!=.[1].i then "input_bytes" else empty end), (if .[0].v!=.[1].v then "spark_version" else empty end)]}}'
