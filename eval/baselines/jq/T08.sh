# T08: is the log complete? The last line must parse and an application end must be present.
#@discover
tail -c 300 "$LOG"; echo

if tail -n 1 "$LOG" | jq -e . > /dev/null 2>&1 && grep -q '"Event":"SparkListenerApplicationEnd"' "$LOG"; then c=true; else c=false; fi; echo "{\"answer\":{\"complete\":$c}}"
