#!/usr/bin/env python3
"""Start (or stop) the History Server for U0 agent runs, reusing eval/run.py's lifecycle.

Usage: shs_up.py LOGDIR APP_ID... | shs_up.py --stop
"""

import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "eval"))
import run  # noqa: E402

if sys.argv[1] == "--stop":
    run.shs_stop()
else:
    os.environ.setdefault("SHS_CONTAINER", run.SHS_NAME)
    print(json.dumps(run.shs_start(os.path.abspath(sys.argv[1]), sys.argv[2:], None)))
