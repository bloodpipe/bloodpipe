"""The parity corpora.

- `eval`: every input of the U1 task set (eval/ground-truth.frozen.json), the
  set parity criteria 1 and 2 are judged on.
- `apache`: Apache Spark's own History Server test logs at v4.1.4, fetched by
  FX1 into fixtures/fetched/. Reported separately as extra coverage (cached
  RDDs, executor exclusion, resource profiles, multiple attempts); they do not
  count towards the gate.

Each item: ref, slug, path (file or rolling directory), shs_name (the name it
gets in the History Server's log directory) and app_id.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "eval", "lib"))
import inputs as I  # noqa: E402

APACHE = os.path.join(REPO, "fixtures", "fetched", "apache-spark-events", "files",
                      "core", "src", "test", "resources", "spark-events")


def slug(ref):
    return re.sub(r"[^a-z0-9]+", "-", ref.lower()).strip("-")


def items(name="eval"):
    out = []
    if name == "eval":
        frozen = json.load(open(os.path.join(REPO, "eval", "ground-truth.frozen.json")))
        for ref in sorted(frozen["inputs"]):
            r = I.resolve(ref)
            if r["sha256"] != frozen["inputs"][ref]["sha256"]:
                sys.exit("input %s changed after the ground truth was frozen" % ref)
            base = os.path.basename(r["path"])
            # The History Server reads a trailing extension as a codec name, so a
            # log named *.json must be renamed before it can load (eval/run.py does the same).
            shs_name = base[:-5] if base.endswith(".json") else base
            out.append({"ref": ref, "slug": slug(ref), "path": r["path"], "shs_name": shs_name,
                        "app_id": r["app_id"]})
    elif name == "apache":
        for f in sorted(os.listdir(APACHE)):
            app = f
            with open(os.path.join(APACHE, f), encoding="utf-8") as fh:
                for line in fh:
                    if '"SparkListenerApplicationStart"' in line:
                        app = json.loads(line).get("App ID", f)
                        break
            out.append({"ref": "apache:" + f, "slug": slug("apache-" + f), "path": os.path.join(APACHE, f),
                        "shs_name": f, "app_id": app})
    return out
