# T05: shuffle write and read deltas between two runs.
for X in "$APP_B" "$APP_C"; do shs "/applications/$X/stages" | jq -c '{w:(map(.shuffleWriteBytes)|add), r:(map(.shuffleReadBytes)|add)}'; done | jq -c -s '{per_run:., answer:{shuffle_write_delta_bytes:(.[1].w-.[0].w), shuffle_read_delta_bytes:(.[1].r-.[0].r)}}'
