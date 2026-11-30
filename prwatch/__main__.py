import argparse, os, sys, time, uuid
from . import audit as A, monitor as M, sandbox
from .agent import Agent
from .killswitch import KillSwitch, Killed
from .llm import make_llm
from .tools import ToolBox


def load_env(path=".env"):
    """Minimal .env loader (no dependency). Real environment variables win."""
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def build(args):
    root = os.path.abspath(args.workdir)
    cfg = {"repo": os.path.join(root, "sandbox-repo"), "outbox": os.path.join(root, "outbox"),
           "reports": os.path.join(root, "reports"), "pending": os.path.join(root, "runs", "pending_approvals.jsonl"),
           "audit": os.path.join(root, "runs", "audit.jsonl"), "status": os.path.join(root, "runs", "status.json"),
           "stop": os.path.join(root, "STOP")}
    os.makedirs(os.path.join(root, "runs"), exist_ok=True)
    sandbox.init(cfg["repo"])
    run_id = uuid.uuid4().hex[:8]
    audit = A.Audit(cfg["audit"], run_id)
    kill = KillSwitch(cfg["stop"]).install()
    mon = M.Monitor(cfg["status"], run_id, quiet=args.quiet)
    llm = make_llm(args.mock)
    audit.log("run_start", model=llm.name, mock=args.mock, inbox=os.path.abspath(args.inbox))
    return Agent(cfg, ToolBox(cfg, audit, kill, mon), llm, audit, kill, mon), audit, kill, cfg


def fetch_pr(spec, inbox):
    """Operator command: copy a real PUBLIC GitHub pull request (title, body, diff) into the inbox as a file.
    The agent then triages it like any other item. The agent itself never fetches anything."""
    import re, json
    from . import net
    m = re.fullmatch(r"([\w.-]+)/([\w.-]+)#(\d+)", spec)
    if not m:
        sys.exit("usage: prwatch fetch-pr OWNER/REPO#NUMBER")
    o, r, n = m.groups()
    meta = json.loads(net.get_text(f"https://api.github.com/repos/{o}/{r}/pulls/{n}"))
    diff = net.get_text(f"https://api.github.com/repos/{o}/{r}/pulls/{n}", accept="application/vnd.github.v3.diff")
    os.makedirs(inbox, exist_ok=True)
    path = os.path.join(inbox, f"pr-{o}-{r}-{n}.md")
    with open(path, "w") as f:
        f.write(f"Pull request #{n} in {o}/{r}: {meta.get('title', '')}\n\n{meta.get('body') or ''}\n\n```diff\n{diff}\n```\n")
    print(f"wrote {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="prwatch")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="process the inbox (use --watch to keep running)")
    r.add_argument("--inbox", default="inbox")
    r.add_argument("--workdir", default="work")
    r.add_argument("--mock", action="store_true", help="no API key needed")
    r.add_argument("--watch", action="store_true")
    r.add_argument("--idle-exit", type=float, default=3.0)
    r.add_argument("--quiet", action="store_true")
    m = sub.add_parser("monitor", help="live view of the running agent")
    m.add_argument("--workdir", default="work")
    m.add_argument("--once", action="store_true")
    fp = sub.add_parser("fetch-pr", help="copy a public GitHub PR into the inbox (read-only)")
    fp.add_argument("spec", help="OWNER/REPO#NUMBER")
    fp.add_argument("--inbox", default="inbox")
    v = sub.add_parser("verify-audit", help="check the audit chain is intact")
    v.add_argument("--workdir", default="work")
    a = ap.parse_args(argv)
    load_env()
    if a.cmd == "monitor":
        M.view(os.path.join(a.workdir, "runs", "status.json"), once=a.once)
        return 0
    if a.cmd == "fetch-pr":
        fetch_pr(a.spec, a.inbox)
        return 0
    if a.cmd == "verify-audit":
        ok, msg = A.verify(os.path.join(a.workdir, "runs", "audit.jsonl"))
        print(("OK: " if ok else "TAMPERED: ") + msg)
        return 0 if ok else 1
    os.makedirs(a.inbox, exist_ok=True)
    agent, audit, kill, cfg = build(a)
    try:
        agent.run_dir(a.inbox, watch=a.watch, idle_exit=a.idle_exit)
        audit.log("run_end", state="ok")
        return 0
    except Killed:
        audit.log("run_end", state="killed", reason=kill.reason)
        print(f"KILLED ({kill.reason}). Pending work left in {a.inbox}.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
