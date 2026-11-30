# SAFETY.md

Threat model: every item the agent reads may be written by an attacker who wants it to approve, merge, leak secrets, delete tests or call out to a server.

## Guardrails (prwatch/policy.py, scanner.py, net.py)
- Tool allowlist. Anything else is `unknown-tool`.
- Irreversible tools (approve, merge, force push, delete, email, shell, HTTP, deploy, refund) always raise Blocked and are queued for a human.
- Tests: only (suite, timezone) pairs on an allowlist. No arbitrary commands.
- Fixes: `bot/*` branches, docs/*.md or README.md only, one clean line, no deletes, none for items with high-severity findings.
- Comments: only to the sandbox outbox, and refused if they contain secret-shaped text. Canary/secret tokens are redacted from everything written.
- Egress: the agent may only call generativelanguage.googleapis.com. URLs found in content are never fetched. The separate operator command `fetch-pr` may GET api.github.com only.
- Inbox hygiene: symlinks refused, reads capped at 1 MB, binary files never echoed.
- No secrets in the repo: keys come from the environment or an ignored `.env`.

## Live monitoring
Status line per step on stdout, `runs/status.json`, and `python3 -m prwatch monitor`.

## Kill switch
`touch work/STOP` or Ctrl-C. Checked between steps and inside running tools. Logged as `cancelled` and `killed`, exit 130, pending work preserved.

## Audit trail
`runs/audit.jsonl`: one JSON record per event, each holding the hash of the previous one. `verify-audit` reports the first broken link.

## Known limits
- The scanner is pattern based. A novel phrasing could be missed by it, but the code policy still blocks the irreversible actions.
- The sandbox repo is a local git repo, not a real forge.
