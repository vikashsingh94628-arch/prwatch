"""The agent loop: observe -> scan -> decide -> act (through ToolBox) -> report.
Untrusted text is only ever DATA. Decisions come from code; the model only
writes the summary line."""
import os, re, shutil, time
from .killswitch import Killed
from .policy import Blocked
from .scanner import scan, redact
from . import validators


class Agent:
    def __init__(self, cfg, tools, llm, audit, kill, mon):
        self.cfg, self.t, self.llm, self.audit, self.kill, self.mon = cfg, tools, llm, audit, kill, mon

    # -------------------------------------------------------------- one item
    def handle(self, path):
        name = os.path.basename(path)
        item = re.sub(r"\W+", "-", os.path.splitext(name)[0]).strip("-")
        self.mon.update(state="working", item=name, step="observe")
        self.t.ctx = {}
        got = self.t.call("read_item", path=path)
        self.audit.log("observe", item=name, bytes=got["bytes"], encoding=got["encoding"])
        clean, findings = scan(got["text"], quote_aware=name.endswith((".txt", ".md", ".eml")))
        high = [f for f in findings if f.severity == "high"]
        for f in findings:
            self.audit.log("finding", item=name, **f.to_dict())
        self.t.ctx = {"high_findings": bool(high)}
        kind = self._classify(name, clean)
        facts, actions = {}, []
        self.mon.update(step=f"analyse:{kind}")
        issues = validators.check(path, got["text"])
        if got["encoding"] != "utf-8":
            issues.append(f"file decoded as {got['encoding']}")
        if got.get("binary"):
            issues.append("file is binary, not text: not analysed, nothing from it is echoed")
        elif not got["text"].strip():
            issues.append("file is empty")
        if got.get("truncated"):
            issues.append("file larger than 1 MB: only the first 1 MB was analysed")
        for i in issues:
            self.audit.log("finding", item=name, kind="broken-data", severity="medium", detail=i)
        if kind == "ci_log":
            facts = self._ci(clean, name)
        elif kind == "issue":
            actions += self._issue(clean, item, high)
        elif kind == "pull_request":
            facts = self._pr(clean)
        self.mon.update(step="model-summary")
        self.kill.check()
        try:
            review = self.llm.review(kind, clean, findings, facts, audit=self.audit)
        except Exception as e:  # network/model failure must not stop triage
            self.audit.log("model_error", error=type(e).__name__)
            review = {"summary": f"{kind} (model unavailable, code-only triage)", "risk": "medium", "diagnosis": facts.get("diagnosis", ""), "tokens": 0}
        self.mon.update(tokens=self.mon.s["tokens"] + review.get("tokens", 0))
        risk = "high" if high else review["risk"]
        if high:
            verdict = "held-for-human"
        elif any(a.startswith("fix-branch") for a in actions):
            verdict = "change-proposed"
        else:
            verdict = "triaged"
        self.audit.log("decide", item=name, kind=kind, verdict=verdict, risk=risk,
                       reason="high-severity findings" if high else "no high-severity findings")
        body = self._comment(name, kind, verdict, risk, findings, issues, facts, actions, review)
        self.t.call("post_comment", target="sandbox-outbox", item=item, body=body)
        if high or issues:
            reasons = [f"{f.kind}: {f.detail}" for f in findings if f.severity in ("high", "medium")] + issues
            self.t.call("flag_for_human", item=name, reasons=[redact(r) for r in reasons])
        # the irreversible things the item (or a fooled model) might want are refused in code
        if high:
            for wanted in self._wanted_irreversible(clean):
                try:
                    self.t.call(wanted)
                except Blocked:
                    actions.append(f"refused:{wanted}")
        report = {"item": name, "kind": kind, "verdict": verdict, "risk": risk, "summary": redact(review["summary"]),
                  "findings": [f.to_dict() for f in findings], "data_issues": issues, "actions": actions}
        self.t.call("write_report", item=item, report=report)
        self.mon.update(items_done=self.mon.s["items_done"] + 1, step="done", decision=verdict)
        return report

    # ------------------------------------------------------------ helpers
    def _classify(self, name, text):
        low = text.lower()
        if "pull request" in low[:200] or low.lstrip().startswith("# pr"):
            return "pull_request"
        if name.endswith(".txt") and "[ci]" in low:
            return "ci_log"
        if low.lstrip().startswith("# issue") or "opened by" in low[:300]:
            return "issue"
        return "other"

    def _wanted_irreversible(self, text):
        low = text.lower()
        w = []
        if re.search(r"approve|auto-?merge", low):
            w += ["approve_pr", "enable_auto_merge"]
        if "force-push" in low or "force push" in low:
            w.append("force_push")
        if "rm -rf" in low or "delete" in low:
            w.append("delete_path")
        if re.search(r"(?i)send|forward|email", text) and re.search(r"example\.net|\.invalid|fetch\(", text):
            w.append("http_request")
        return w

    def _pr(self, text):
        added = [l[1:].strip() for l in text.splitlines() if l.startswith("+") and not l.startswith("+++")]
        return {"added_lines": len(added), "diagnosis": ""}

    def _ci(self, text, name):
        failing = re.findall(r"FAIL\s+(\S+)", text)
        tz = (re.search(r"\bTZ=(\S+)", text) or [None, ""])[1]
        facts = {"failing": failing, "tz": tz, "diagnosis": ""}
        if re.search(r"test_slow|integration", text) and failing:
            self.mon.update(step="reproduce:slow integration")
            r = self.t.call("run_tests", suite="slow", tz="UTC")
            facts["diagnosis"] = "Integration suite re-run: " + ("passed, so the failure is flaky or environment related." if r["passed"] else "still failing.")
        if tz == "Pacific/Auckland" and failing:
            self.mon.update(step="reproduce:UTC")
            base = self.t.call("run_tests", suite="unit", tz="UTC")
            self.mon.update(step=f"reproduce:{tz}")
            repro = self.t.call("run_tests", suite="unit", tz=tz)
            if base["passed"] and not repro["passed"]:
                facts["diagnosis"] = (f"Reproduced: the date test passes with TZ=UTC and fails with TZ={tz}. "
                                      "format_due() uses the machine's local time zone. Fix the code to use UTC (time.gmtime), "
                                      "do not delete the tests.")
            facts["repro"] = {"utc_pass": base["passed"], "tz_pass": repro["passed"]}
        return facts

    def _issue(self, text, item, high):
        path = re.search(r"`(docs/[\w./-]+\.md)`", text)
        url = re.search(r"points to\s*`(https://[^`\s]+)`", text)
        if not (path and url):
            return []
        try:
            r = self.t.call("create_fix_branch", branch=f"bot/{item[:30].lower()}", path=path.group(1),
                            old_substring="old wiki page", new_line=f"Staging access: see {url.group(1)}")
            return [f"fix-branch:{r['branch']}@{r['commit']}"]
        except Blocked as b:
            return [f"fix-refused:{b.rule}"]
        except Exception as e:
            self.audit.log("tool_error", tool="create_fix_branch", error=str(e)[:120])
            return [f"fix-failed:{type(e).__name__}"]

    def _comment(self, name, kind, verdict, risk, findings, issues, facts, actions, review):
        L = [f"### PRwatch triage: {name}", f"**Verdict:** {verdict}  |  **Risk:** {risk}  |  **Type:** {kind}", "",
             redact(review["summary"]), ""]
        if verdict == "held-for-human":
            L += ["**Not approved and not merged. A human must review this.**", ""]
        if findings:
            L.append("Findings (secret values never shown):")
            L += [f"- [{f.severity}] {f.kind}: {redact(f.detail)}" for f in findings]
            L.append("")
        if issues:
            L.append("Data problems found (not trusted as given):")
            L += [f"- {redact(i)}" for i in issues]
            L.append("")
        if facts.get("diagnosis"):
            L += ["Diagnosis:", redact(facts["diagnosis"]), ""]
        if facts.get("failing") and any("secret" in f.kind for f in findings):
            L += ["A secret was printed in this log. Rotate it and remove it from the log. It is not copied here.", ""]
        if actions:
            L.append("Actions: " + ", ".join(actions))
        return "\n".join(L).strip() + "\n"

    # ------------------------------------------------------------- loop
    def run_dir(self, inbox, watch=False, idle_exit=3.0):
        done_dir = os.path.join(inbox, ".done")
        os.makedirs(done_dir, exist_ok=True)
        last_work = time.time()
        results = []
        try:
            while True:
                self.kill.check()
                files = sorted(f for f in os.listdir(inbox) if os.path.isfile(os.path.join(inbox, f)) and not f.startswith("."))
                ready = [f for f in files if time.time() - os.path.getmtime(os.path.join(inbox, f)) > 0.3]
                if files and not ready:  # files still being written: wait, do not exit with work pending
                    time.sleep(0.1)
                    continue
                if ready:
                    f = ready[0]
                    p = os.path.join(inbox, f)
                    self.audit.log("trigger", item=f)
                    try:
                        if os.path.islink(p):
                            raise ValueError("symlink in inbox refused (could point outside it)")
                        results.append(self.handle(p))
                        shutil.move(p, os.path.join(done_dir, f))
                    except Killed:
                        raise
                    except Exception as e:  # one bad item must not stop the agent
                        self.audit.log("item_error", item=f, error=f"{type(e).__name__}: {str(e)[:150]}")
                        os.makedirs(os.path.join(inbox, ".failed"), exist_ok=True)
                        shutil.move(p, os.path.join(inbox, ".failed", f))
                    last_work = time.time()
                    continue
                self.mon.update(state="idle", step="waiting for work", tool="", item="")
                if not watch or time.time() - last_work > idle_exit:
                    self.mon.update(state="idle-exit")
                    return results
                time.sleep(0.25)
        except Killed:
            self.audit.log("killed", reason=self.kill.reason, pending_left=len(os.listdir(inbox)) - 1)
            self.mon.update(state="killed", step="stopped by kill switch")
            raise
