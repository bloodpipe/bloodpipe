# T08: is the log complete? The application must be listed and its attempt completed.
shs /applications | jq -c --arg app "$APP" '(map(select(.id==$app))[0]) as $a | {listed:($a!=null), answer:{complete:(($a.attempts[0].completed)//false)}}'
