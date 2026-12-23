#!/usr/bin/env bash
# For every open issue PR $PR of $REPO closes:
#   - it has no open sub-issues (a parent closes with its last sub-issue);
#   - it has a "Done when";
#   - $TRUSTED's latest verifier report for exactly this head and this issue says PASS.
# Pipeline chores (issues in respite-docs, or labelled docs:auto) need the first two, not the report. The rules and the
# reading of "Closes" are those of respite-docs scripts/local-ci/lib.sh; its platform rule is not here. The output
# `head` is the commit these answers are for: merge with --match-head-commit, so nothing pushed since goes in with it.
# The output `issues` is what the merge may close: close those, and don't read the description a second time.
# bash 3.2 (macOS) is enough.
set -euo pipefail

fail=0; may_close=""
refuse() { echo "::error::$1"; fail=1; }

pr=$(gh pr view "$PR" -R "$REPO" --json body,headRefOid,comments)
head=$(jq -r .headRefOid <<<"$pr")
if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "head=$head" >> "$GITHUB_OUTPUT"; fi
# "does not close #3" and "won't fix #4" are not closes; a bare #n is an issue of this repo.
refs=$(jq -r '.body // ""' <<<"$pr" |
  perl -CSD -Mutf8 -pe 's/(?:\b(?:not|never|no\s+longer)|n[\x{27}\x{2019}]t)\s+(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+[A-Za-z0-9._\/-]*#\d+//gi' |
  perl -CSD -ne 'while (/\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+(Intently-app\/[A-Za-z0-9._-]+)?#(\d+)/gi) { print(($1 // $ENV{REPO}), " $2\n") }' |
  sort -u)
[ -n "$refs" ] || { echo "The pull request closes no issue; nothing to verify."; exit 0; }

# shellcheck disable=SC2016  # GraphQL variables, not shell ones
query='query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){issueOrPullRequest(number:$n){__typename
  ...on Issue{state body labels(first:50){nodes{name}} subIssues(first:100){nodes{state}}}}}}'
while read -r slug n; do
  ref="$slug#$n"
  issue=$(gh api graphql -F o="${slug%%/*}" -F r="${slug#*/}" -F n="$n" -f query="$query" --jq .data.repository.issueOrPullRequest) ||
    { refuse "$ref could not be read, so it is not known whether it may close"; continue; }
  [ "$(jq -r .__typename <<<"$issue")" = Issue ] || { refuse "$ref is a pull request, and the merge would close it"; continue; }
  [ "$(jq -r .state <<<"$issue")" = OPEN ] || { echo "$ref is already closed"; continue; }
  open=$(jq '[.subIssues.nodes[] | select(.state == "OPEN")] | length' <<<"$issue")
  [ "$open" = 0 ] || refuse "$ref has $open open sub-issue(s); a parent closes when its last sub-issue does"
  jq -e '.body // "" | test("done when"; "i")' <<<"$issue" >/dev/null || refuse "$ref has no 'Done when'; add checkable criteria first"
  if [ "$slug" = Intently-app/respite-docs ] || jq -e '[.labels.nodes[].name] | index("docs:auto")' <<<"$issue" >/dev/null; then
    echo "$ref is a pipeline chore; no verifier needed"; may_close="$may_close $ref"; continue
  fi
  verdict=$(jq -r --arg h "$head" --arg i "$ref" --arg who "$TRUSTED" '
    [.comments[] | select(.author.login == $who) | .body // ""
     | scan("<!-- respite-verify v1 head=([0-9a-f]{40}) issue=([A-Za-z0-9._/-]+#[0-9]+) verdict=(PASS|FAIL) -->")
     | select(.[0] == $h and .[1] == $i) | .[2]] | last // "NONE"' <<<"$pr")
  case "$verdict" in
    PASS) echo "$ref: verifier PASS for ${head:0:7}"; may_close="$may_close $ref" ;;
    FAIL) refuse "the verifier's latest report for $ref on ${head:0:7} says FAIL" ;;
    *) refuse "no verifier report for $ref on ${head:0:7}. Run the verifier, then add the auto:merge label again" ;;
  esac
done <<<"$refs"
if [ "$fail" = 0 ] && [ -n "${GITHUB_OUTPUT:-}" ]; then echo "issues=${may_close# }" >> "$GITHUB_OUTPUT"; fi
[ "$fail" = 0 ] || echo "Not merged. Write \"Part of\" or \"Refs\" for an issue this pull request does not finish. Rules: Intently-app/tracker runbooks/done-and-verify.md"
exit "$fail"
