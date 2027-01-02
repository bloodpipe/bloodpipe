# Records docs/brand/demo.mp4 for the README and the Week 1 clip.
# Run from the repository root:
#   PATH="$PWD:$PATH" vhs docs/brand/demo.tape
# It uses the built ./bloodpipe (or one on PATH) and the two tracked test
# logs, copied to a temporary directory so no paths show on screen.

Output "docs/brand/demo.mp4"
Set FontSize 22
Set Width 1760
Set Height 990
Set Padding 24
Set TypingSpeed 30ms
Set Theme "Catppuccin Mocha"

Hide
Type 'T=$(mktemp -d); cp oracle/vectors/baseline-b/events.jsonl $T/before.jsonl; cp oracle/vectors/candidate-c/events.jsonl $T/after.jsonl; cd $T; clear'
Enter
Sleep 500ms
Show

Type "bloodpipe diff --summary before.jsonl after.jsonl"
Enter
Sleep 4s
Type "bloodpipe tui after.jsonl"
Enter
Sleep 4s
Enter
Sleep 5s
Type "q"
Sleep 2s
