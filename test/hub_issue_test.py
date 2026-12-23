#!/usr/bin/env python3
"""Runs the shell step of .github/workflows/hub-issue.yml against a stand-in `gh`: python3 test/hub_issue_test.py

The step gets no event name: any run that survives the concurrency group has to do the whole job. Needs bash and jq.
No network.
"""
import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "..", ".github", "workflows", "hub-issue.yml")) as f:
    TEXT = f.read()
STEP = textwrap.dedent(TEXT.split("- name: Hub and Stage")[1].split("run: |\n")[1])
ENV = dict(re.findall(r'^  (HUB_PROJECT|STAGE_FIELD|API_VERSION): "([^"]+)"', TEXT, re.M))

GH = r"""#!/usr/bin/env python3
import json, os, subprocess, sys
a = sys.argv[1:]; path = os.environ["FAKE"]; d = json.load(open(path))
def out(v):
    q = a[a.index("--jq") + 1] if "--jq" in a else "."
    sys.exit(subprocess.run(["jq", "-r", q], input=json.dumps(v), text=True).returncode)
def save(): json.dump(d, open(path, "w"))
if a[:2] == ["project", "item-add"]: d["hub"] += 1; save()
elif a[:2] == ["issue", "comment"]: d["comments"].append(a[a.index("--body") + 1]); save()
elif a[0] == "api":
    url = next(x for x in a if x.startswith("repos/"))
    if d.get("down") and d["down"] in url: sys.exit("HTTP 502")
    if url.endswith("/issue-field-values"):
        if "POST" in a: d["stage"] = json.load(sys.stdin)["issue_field_values"][0]["value"]; save()
        else: out([{"issue_field_id": 1, "single_select_option": None}] + ([{"issue_field_id": int(os.environ["STAGE_FIELD"]), "single_select_option": {"name": d["stage"]}}] if d["stage"] else []))
    elif url.endswith("/comments"): out([{"id": i, "body": b} for i, b in enumerate(d["comments"])])
    else: out({"state": d["state"], "state_reason": d["reason"], "labels": [{"name": l} for l in d["labels"]]})
"""


class HubIssue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        gh = os.path.join(self.tmp.name, "gh")
        with open(gh, "w") as f:
            f.write(GH)
        os.chmod(gh, 0o755)
        self.fake = os.path.join(self.tmp.name, "issue.json")

    def issue(self, state="open", reason=None, labels=(), stage="", down=None):
        with open(self.fake, "w") as f:
            json.dump(dict(state=state, reason=reason, labels=list(labels), stage=stage, hub=0, comments=[], down=down), f)

    def run_step(self):
        env = dict(os.environ, **ENV, PATH=self.tmp.name + os.pathsep + os.environ["PATH"], FAKE=self.fake,
                   REPO="Intently-app/x", N="7", OWNER="Intently-app", URL="https://github.com/Intently-app/x/issues/7")
        r = subprocess.run(["bash", "-c", STEP], env=env, capture_output=True, text=True)
        with open(self.fake) as f:
            return r, json.load(f)

    def test_a_new_issue_reaches_the_hub_whichever_run_survives(self):
        self.issue(labels=["bug", "project:x", "platform:wear"])
        r, now = self.run_step()
        self.assertEqual((r.returncode, now["hub"], now["stage"]), (0, 1, "Todo"), r.stderr)

    def test_running_twice_changes_nothing(self):
        self.issue(labels=["agent:ready"], stage="In progress")
        self.run_step()
        _, now = self.run_step()
        self.assertEqual((now["stage"], len(now["comments"])), ("In progress", 1))

    def test_closed(self):
        for reason, want in (("completed", "Done"), ("not_planned", "In progress")):
            self.issue(state="closed", reason=reason, stage="In progress")
            r, now = self.run_step()
            self.assertEqual((r.returncode, now["stage"], now["hub"]), (0, want, 0), r.stderr)

    def test_reopened(self):
        self.issue(reason="reopened", stage="Done")
        self.assertEqual(self.run_step()[1]["stage"], "Todo")

    def test_chores_are_left_alone(self):
        self.issue(labels=["bug", "chore"])
        r, now = self.run_step()
        self.assertEqual((r.returncode, now["hub"], now["stage"]), (0, 0, ""))

    def test_a_failed_read_never_resets_the_stage(self):
        for down in ("/issue-field-values", "/issues/7"):
            self.issue(stage="In progress", down=down)
            r, now = self.run_step()
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(now["stage"], "In progress")


if __name__ == "__main__":
    unittest.main()
