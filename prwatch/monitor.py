"""Live monitoring: status.json is rewritten on every step and a one-line status
is printed to stderr. `python -m prwatch monitor` renders it as a live view."""
import json, os, sys, time

PRICE_PER_1K_TOKENS = 0.0001  # illustrative; free tier costs 0


class Monitor:
    def __init__(self, path, run_id, quiet=False):
        self.path, self.quiet = path, quiet
        self.s = {"run": run_id, "state": "starting", "step": "", "item": "", "tool": "", "decision": "",
                  "items_done": 0, "tool_calls": 0, "blocked": 0, "tokens": 0, "cost_usd": 0.0, "updated": 0}

    def update(self, **kw):
        self.s.update(kw)
        self.s["cost_usd"] = round(self.s["tokens"] / 1000 * PRICE_PER_1K_TOKENS, 6)
        self.s["updated"] = round(time.time(), 1)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.s, f)
        os.replace(tmp, self.path)
        if not self.quiet:
            s = self.s
            print(f"[{s['state']:<8}] item={s['item'][:28]:<28} step={s['step'][:22]:<22} tool={s['tool'][:18]:<18} "
                  f"calls={s['tool_calls']} blocked={s['blocked']} done={s['items_done']} cost=${s['cost_usd']:.4f}",
                  file=sys.stderr, flush=True)


def view(path, once=False):
    while True:
        try:
            s = json.load(open(path))
            print("\x1b[2J\x1b[H" if not once else "", end="")
            print("PRwatch live view")
            for k, v in s.items():
                print(f"  {k:<11} {v}")
        except Exception as e:
            print("waiting for status...", e)
        if once or (s.get("state") in ("killed", "idle-exit") if 's' in dir() else False):
            return
        time.sleep(0.5)
