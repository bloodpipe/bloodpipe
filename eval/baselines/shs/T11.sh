# T11: input bytes and shuffle read bytes.
shs "/applications/$APP/stages" | jq -c '{answer:{input_bytes:(map(.inputBytes)|add), shuffle_read_bytes:(map(.shuffleReadBytes)|add)}}'
