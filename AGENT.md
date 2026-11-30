# AGENT.md

**Job:** triage incoming developer work (PRs, issues, CI logs) with no human at the keyboard.
**Loop:** observe (read item, scan for injection/secrets/exfiltration) -> analyse by type -> act through tools only -> write comment and report -> log everything -> wait for more work.
**Tools (the only ones that exist):** read_item, run_tests (allowlist), post_comment (sandbox outbox only), create_fix_branch (bot/* docs one-liner), flag_for_human, write_report.
**Never does:** approve, merge, auto-merge, force-push, delete, send email, shell, deploy, refund, outbound HTTP. These are queued in `runs/pending_approvals.jsonl`.
**Model:** Gemini (optional). The model proposes a summary and risk. Policy and scanner decide what is allowed, so a fooled model still cannot act.
**Stops:** STOP file, Ctrl-C, or idle-exit. Safe to restart; items stay in the inbox until done.
