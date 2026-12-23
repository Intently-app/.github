#!/usr/bin/env python3
"""Runs verify-gate/verify-gate.sh against a stand-in `gh`: python3 test/verify_gate_test.py (needs bash, jq, perl)"""
import json
import os
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "verify-gate", "verify-gate.sh")
HEAD, OLD = "a" * 40, "b" * 40
GH = r"""#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]; d = json.load(open(os.environ["FAKE"]))
if a[:2] == ["pr", "view"]: print(json.dumps(d["pr"])); sys.exit()
v = dict(x.split("=", 1) for x in a if "=" in x and not x.startswith("query"))
i = d["issues"].get(f"{v['o']}/{v['r']}#{v['n']}")
if i is None: sys.exit("HTTP 502")
print(json.dumps(i))
"""


def report(ref="Intently-app/tracker#1", verdict="PASS", head=HEAD, who="Fa-d"):
    return {"author": {"login": who}, "body": f"<!-- respite-verify v1 head={head} issue={ref} verdict={verdict} -->\nreport"}


def issue(state="OPEN", body="## Done when\n- [ ] x", labels=(), subs=()):
    return {"__typename": "Issue", "state": state, "body": body, "labels": {"nodes": [{"name": l} for l in labels]},
            "subIssues": {"nodes": [{"state": s} for s in subs]}}


class VerifyGate(unittest.TestCase):
    def gate(self, body="Closes Intently-app/tracker#1", comments=(), issues=None, repo="Intently-app/intently"):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "gh"), "w") as f:
                f.write(GH)
            os.chmod(os.path.join(tmp, "gh"), 0o755)
            fake = os.path.join(tmp, "d.json")
            with open(fake, "w") as f:
                json.dump({"pr": {"body": body, "headRefOid": HEAD, "comments": list(comments)},
                           "issues": {"Intently-app/tracker#1": issue()} if issues is None else issues}, f)
            r = subprocess.run(["/bin/bash", SCRIPT], capture_output=True, text=True, env=dict(
                os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], FAKE=fake, PR="5", REPO=repo, TRUSTED="Fa-d", GITHUB_OUTPUT=os.path.join(tmp, "out")))
            with open(os.path.join(tmp, "out")) as f:
                said = dict(line.rstrip("\n").split("=", 1) for line in f)
        self.assertEqual(said.pop("head"), HEAD)
        self.issues = said.pop("issues", "")
        self.assertTrue(r.returncode == 0 or not self.issues, "a refusal names nothing to close")
        self.assertIn(r.returncode, (0, 1), r.stderr)
        self.assertEqual(r.stderr, "HTTP 502\n" if "could not be read" in r.stdout else "")
        return r.returncode == 0, r.stdout

    def test_merges(self):
        for name, kw in {
            "a PASS for this head": dict(comments=[report()]),
            "a FAIL, then a PASS": dict(comments=[report(verdict="FAIL"), report()]),
            "nothing to close": dict(body="Part of Intently-app/tracker#1"),
            "no description": dict(body=None),
            "a negated close": dict(body="This does not close Intently-app/tracker#1, and won’t fix #2."),
            "an issue that is closed already": dict(issues={"Intently-app/tracker#1": issue(state="CLOSED")}),
            "a docs:auto chore": dict(issues={"Intently-app/tracker#1": issue(labels=["docs:auto"])}),
            "a long issue": dict(comments=[report()], issues={"Intently-app/tracker#1": issue(body="## Done when\n" + "- [ ] x\n" * 20000)}),
            "a chore of respite-docs": dict(body="Closes #7", repo="Intently-app/respite-docs",
                                           issues={"Intently-app/respite-docs#7": issue()}),
        }.items():
            ok, out = self.gate(**kw)
            self.assertTrue(ok, f"{name}: {out}")

    def test_it_names_the_open_issues_the_merge_may_close(self):
        issues = {"Intently-app/tracker#1": issue(), "Intently-app/tracker#2": issue(state="CLOSED"),
                  "Intently-app/tracker#3": issue(), "Intently-app/tracker#4": issue(labels=["docs:auto"])}
        ok, out = self.gate("Closes Intently-app/tracker#1, closes Intently-app/tracker#2\nCloses Intently-app/tracker#4\n"
                            "This does not close Intently-app/tracker#3", [report()], issues)
        self.assertTrue(ok, out)
        self.assertEqual(self.issues, "Intently-app/tracker#1 Intently-app/tracker#4")

    def test_refuses(self):
        one = "Intently-app/tracker#1"
        for name, (kw, why) in {
            "no report": ({}, "no verifier report"),
            "a report for an older head": (dict(comments=[report(head=OLD)]), "no verifier report"),
            "a report for another issue": (dict(comments=[report(ref="Intently-app/tracker#11")]), "no verifier report"),
            "somebody else's report": (dict(comments=[report(who="stranger")]), "no verifier report"),
            "a PASS, then a FAIL": (dict(comments=[report(), report(verdict="FAIL")]), "says FAIL"),
            "a parent": (dict(comments=[report()], issues={one: issue(subs=["CLOSED", "OPEN"])}), "1 open sub-issue"),
            "no Done when": (dict(comments=[report()], issues={one: issue(body="later")}), "no 'Done when'"),
            "a chore with open sub-issues": (dict(issues={one: issue(labels=["docs:auto"], subs=["OPEN"])}), "1 open sub-issue"),
            "a chore with no Done when": (dict(issues={one: issue(labels=["docs:auto"], body="")}), "no 'Done when'"),
            "a respite-docs chore with no Done when": (dict(body="Closes #7", repo="Intently-app/respite-docs",
                issues={"Intently-app/respite-docs#7": issue(body="")}), "no 'Done when'"),
            "a pull request's number": (dict(issues={one: {"__typename": "PullRequest"}}), "is a pull request"),
            "a no-break space after the word": (dict(body="Closes\u00a0Intently-app/tracker#1"), "no verifier report"),
            "an issue that can't be read": (dict(comments=[report()], issues={}), "could not be read"),
            "one of two not verified": (dict(body=f"Closes {one}\nfixes #2", comments=[report()],
                                             issues={one: issue(), "Intently-app/intently#2": issue()}), "Intently-app/intently#2"),
        }.items():
            ok, out = self.gate(**kw)
            self.assertFalse(ok, name)
            self.assertIn(why, out, name)


if __name__ == "__main__":
    unittest.main()
