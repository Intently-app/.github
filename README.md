# Intently-app/.github

Shared GitHub settings for the Intently-app org.

- `.github/workflows/hub-issue.yml`: a reusable workflow that keeps an issue on the org Hub and its Stage field in
  step. Every issue repo calls it (see the file's header). It runs as the org's GitHub App (org secrets
  `HUB_APP_ID`, `HUB_APP_PRIVATE_KEY`, made by `Intently-app/tracker/scripts/create_hub_app.py`).
- `verify-gate/`: an action that fails unless every open issue a pull request closes may close, with the verifier's PASS
  for that exact head. The merge job of a code repo runs it just before it merges:

  ```yaml
  - name: Refuse a close without the verifier's PASS
    if: steps.gate.outputs.go == 'true'
    uses: Intently-app/.github/verify-gate@main
    with: {pr: "${{ github.event.pull_request.number }}", token: "${{ secrets.RESPITE_PIPELINE_TOKEN || github.token }}"}
  ```

  Test it with `python3 test/verify_gate_test.py`.

The protocol for agents is [Intently-app/tracker AGENTS.md](https://github.com/Intently-app/tracker/blob/main/AGENTS.md).
