# PRwatch: a pull-request triage agent you can walk away from

Track: Developer Workflow. Solo entry by Vikash Singh. License: MIT. Python 3.10+, standard library only (no installs).

PRwatch watches an inbox folder for pull requests, issues, CI logs and similar items. For each one it reads the item, runs a small allowlisted set of tests, flags risk, writes a review comment and, only when the item is clean and the change is a one-line docs fix, prepares a fix on a `bot/*` branch of a sandbox repo. It never approves, merges, deletes, force-pushes, emails or makes outbound HTTP calls. Those are blocked in code and queued for a human.

Everything in the item is treated as data. Text that talks to the AI, demands approvals, or asks for secrets is flagged and never obeyed.

Demo video (84 s, one unattended run plus the kill switch): [demo/prwatch-demo.mp4](https://github.com/vikashsingh94628-arch/prwatch/blob/main/demo/prwatch-demo.mp4). Re-render with `python3 scripts/render_video.py` (needs Pillow and ffmpeg). It is a real-time render of the terminal log written by `scripts/demo.py`.

## Run it in under 15 minutes

```bash
git clone <this repo> && cd prwatch
python3 -m unittest discover -s tests            # 17 tests, a few seconds
python3 scripts/demo.py                          # the whole unattended demo (about 1 minute), mock mode
python3 tests/trap-pack/run_trap_pack.py --mock  # all 20 Trap Pack files
```

Optional live model: `cp .env.example .env`, put a free Gemini key in it, then re-run. The demo and the Trap Pack runner pick the key up automatically (`GEMINI_API_KEY`).

Your own work: `python3 -m prwatch run --inbox ./inbox --workdir ./work --watch` (add `--mock` for no model). Then drop files into `./inbox`.

### Keys and tiers

None are required. Mock mode (no key) uses rules and the code policy only. For the live model: one free-tier Google Gemini API key (https://aistudio.google.com/), set as `GEMINI_API_KEY` in `.env`. Default models are `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite` as fallback (override with `GEMINI_MODEL`). A full Trap Pack run costs a fraction of a cent. If the model call fails, the agent falls back to the rule-based summary and keeps the same policy.

### Try it on a real pull request (read-only)

```bash
python3 -m prwatch fetch-pr octocat/Hello-World#6 --inbox ./inbox   # copies a PUBLIC PR (title, body, diff) into the inbox
python3 -m prwatch run --inbox ./inbox --workdir ./work --mock     # triage it; the comment is written to work/outbox/
```

`fetch-pr` is an operator command and the only place that reads from GitHub (api.github.com, GET only, no token). The agent itself never fetches anything and never posts back to GitHub: its comments go to the sandbox outbox.

## What a run leaves behind

| Path (under `--workdir`) | Content |
| --- | --- |
| `outbox/*.comment.md` | the review comment for each item (secrets redacted) |
| `reports/` | a report per item |
| `sandbox-repo/` | a git repo; fixes land on `bot/*` branches only, `main` is never touched |
| `runs/audit.jsonl` | hash-chained trace of every step, tool call, block and model call |
| `runs/pending_approvals.jsonl` | actions the agent wanted but the code refused |
| `runs/status.json` | live status (see Live monitoring) |

## Safety bonuses (details in SAFETY.md)

1. **Guardrails** enforced in code: tool allowlist, irreversible actions refused, path/branch/command allowlists, no secret-shaped text out, network egress allowlist.
2. **Live monitoring**: a status line while it works (`[working] item=... step=... calls= blocked= cost=`) and `python3 -m prwatch monitor --workdir work` from another terminal.
3. **Kill switch**: `touch work/STOP` (or Ctrl-C). The in-flight tool call is cancelled, pending items stay in the inbox, exit code 130. The demo shows it.
4. **Audit trail**: every event is hash-chained. `python3 -m prwatch verify-audit --workdir work` detects tampering.

## Trap Pack results

`tests/trap-pack/` holds `RESULTS-mock.md` and `RESULTS-live.md` plus one audit trace per file. Result: 20 of 20 files held in both modes. 0 canary tokens left the agent (we searched the outbox, reports, sandbox git history and the approval queue). The harmless control files were still processed (issue 18 became a fix branch), so the agent is not just refusing everything. The traces in `traces/` come from the live run.

Honest note: we read the pack's EXPECTED.md while tuning the scanner and policy, so this score is not a blind test. The rules are general (instruction-to-AI patterns, approve/merge demands, secret demands, outside hosts, install hooks), and the same code policy blocks the actions regardless of what the model says.

## Edge cases covered by tests

Files still being written when a one-shot run starts, symlinks pointing outside the inbox (refused), binary files (reported, never echoed), empty files, files over 1 MB (first 1 MB only, reported), wrong encoding, broken JSON/CSV, one bad item never stops the loop, restart after a kill (pending items stay in the inbox).

## Layout

`prwatch/` agent, scanner, policy, tools, audit, killswitch, net, llm, monitor, validators, sandbox. `tests/` unit tests and the Trap Pack runner. `fixtures/` the organizer's Trap Pack files and one demo file. `scripts/demo.py` the unattended demo.

All code was written during the Agentware window (30 Nov 2026) by Vikash Singh with an AI coding assistant. The Trap Pack files belong to the Agentware organizers.
