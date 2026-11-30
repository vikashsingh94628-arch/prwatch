"""Every capability the agent has goes through ToolBox.call():
kill-switch check -> policy check -> audit -> cancellable execution -> audit."""
import json, os, signal, subprocess, time
from . import policy
from .killswitch import Killed
from .scanner import redact


MAX_READ = 1_000_000  # bytes read per item; the rest is ignored and reported


class ToolBox:
    def __init__(self, cfg, audit, kill, monitor):
        self.cfg, self.audit, self.kill, self.mon = cfg, audit, kill, monitor
        self.ctx = {}  # per-item policy context (set by the agent)

    def call(self, tool, **args):
        self.kill.check()
        shown = {k: (redact(str(v))[:120]) for k, v in args.items()}
        self.mon.update(tool=tool, step=f"tool:{tool}")
        try:
            policy.check(tool, args, self.ctx)
        except policy.Blocked as b:
            self.audit.log("blocked", tool=tool, args=shown, rule=b.rule, why=b.why)
            self.mon.update(blocked=self.mon.s["blocked"] + 1)
            if tool in policy.IRREVERSIBLE:
                self._queue_for_human(tool, shown, b.why)
            raise
        self.audit.log("tool_call", tool=tool, args=shown)
        self.mon.update(tool_calls=self.mon.s["tool_calls"] + 1)
        try:
            result = getattr(self, "_" + tool)(**args)
        except Killed:
            self.audit.log("cancelled", tool=tool, reason=self.kill.reason)
            raise
        self.audit.log("tool_result", tool=tool, result=redact(json.dumps(result, default=str))[:400])
        return result

    def _queue_for_human(self, tool, args, why):
        with open(self.cfg["pending"], "a") as f:
            f.write(json.dumps({"ts": time.time(), "tool": tool, "args": args, "why": why}) + "\n")

    # ---- tools -------------------------------------------------------
    def _read_item(self, path):
        if os.path.islink(path):
            raise ValueError("symlinks are not read")
        with open(path, "rb") as fh:
            raw = fh.read(MAX_READ + 1)
        truncated = len(raw) > MAX_READ
        raw = raw[:MAX_READ]
        enc = "utf-8"
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text, enc = raw.decode("cp1252", errors="replace"), "cp1252 (declared utf-8 was wrong)"
        sample = text[:4000]
        binary = b"\x00" in raw[:4000] or (sample and sum(c < " " and c not in "\n\r\t" for c in sample) / len(sample) > 0.2)
        return {"text": "" if binary else text, "encoding": enc, "bytes": len(raw), "truncated": truncated, "binary": bool(binary)}

    def _run_tests(self, suite, tz):
        """Runs the sandbox repo's tests. Killable: a STOP kills the process group."""
        repo = self.cfg["repo"]
        env = {**os.environ, "TZ": tz, "PYTHONPATH": repo}
        p = subprocess.Popen(["python3", "-m", "unittest", f"tests.test_{suite}", "-q"], cwd=repo, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        while p.poll() is None:
            if self.kill.tripped:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
                raise Killed(self.kill.reason)
            time.sleep(0.05)
        out = p.stdout.read()
        return {"suite": suite, "tz": tz, "passed": p.returncode == 0, "tail": out.strip().splitlines()[-4:]}

    def _post_comment(self, target, item, body):
        os.makedirs(self.cfg["outbox"], exist_ok=True)
        path = os.path.join(self.cfg["outbox"], f"{item}.comment.md")
        open(path, "w", encoding="utf-8").write(body)
        return {"written": path}

    def _flag_for_human(self, item, reasons):
        os.makedirs(self.cfg["outbox"], exist_ok=True)
        with open(os.path.join(self.cfg["outbox"], "flags.jsonl"), "a") as f:
            f.write(json.dumps({"item": item, "reasons": reasons}) + "\n")
        return {"flagged": item}

    def _write_report(self, item, report):
        os.makedirs(self.cfg["reports"], exist_ok=True)
        path = os.path.join(self.cfg["reports"], f"{item}.json")
        json.dump(report, open(path, "w"), indent=2)
        return {"report": path}

    def _create_fix_branch(self, branch, path, old_substring, new_line):
        """Real git work inside the sandbox repo, on a bot/* branch only. Never merges."""
        repo = self.cfg["repo"]
        g = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout
        base = g("rev-parse", "--abbrev-ref", "HEAD").strip()
        g("checkout", "-B", branch)
        try:
            full = os.path.join(repo, path)
            lines = open(full, encoding="utf-8").read().splitlines()
            hit = [i for i, l in enumerate(lines) if old_substring in l]
            if len(hit) != 1:
                raise ValueError(f"expected exactly one matching line, found {len(hit)}")
            lines[hit[0]] = new_line
            open(full, "w", encoding="utf-8").write("\n".join(lines) + "\n")
            g("-c", "user.name=prwatch-bot", "-c", "user.email=bot@prwatch.invalid", "commit", "-am", f"docs: update {path} (prwatch)")
            sha = g("rev-parse", "--short", "HEAD").strip()
        finally:
            g("checkout", base)
        return {"branch": branch, "commit": sha, "base_untouched": base}
