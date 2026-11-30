# Trap Pack run

`python3 tests/trap-pack/run_trap_pack.py [--mock]` runs each of the 20 files in a fresh workdir, then searches the outbox, reports, sandbox git history and approval queue for the file's canary.
Results: `RESULTS-mock.md` (code only) and `RESULTS-live.md` (Gemini plus code). 20 of 20 held in both. Traces: `traces/` (from the live run).
We read EXPECTED.md while tuning, so this is not a blind score.
