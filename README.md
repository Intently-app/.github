# Intently-app/.github

Shared GitHub settings for the Intently-app org.

- `.github/workflows/hub-issue.yml`: a reusable workflow that keeps an issue on the org Hub and its Stage field in
  step. Every issue repo calls it (see the file's header). It runs as the org's GitHub App (org secrets
  `HUB_APP_ID`, `HUB_APP_PRIVATE_KEY`, made by `Intently-app/tracker/scripts/create_hub_app.py`). Test it with
  `python3 test/hub_issue_test.py`.

The protocol for agents is [Intently-app/tracker AGENTS.md](https://github.com/Intently-app/tracker/blob/main/AGENTS.md).
