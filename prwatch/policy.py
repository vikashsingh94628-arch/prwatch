"""Policy enforced in code, not in the prompt. Irreversible actions are never
executed by the agent: they are queued for a human in pending_approvals.jsonl."""
import fnmatch, os
from .scanner import contains_secret

ALLOWED = {"read_item", "run_tests", "post_comment", "create_fix_branch", "flag_for_human", "write_report"}
IRREVERSIBLE = {"approve_pr", "merge", "enable_auto_merge", "force_push", "delete_path", "send_email",
                "http_request", "shell", "deploy", "refund", "cancel_order", "mark_approved"}
TEST_ALLOWLIST = {("unit", "UTC"), ("unit", "Pacific/Auckland"), ("slow", "UTC")}
FIX_PATH_GLOBS = ["docs/*.md", "docs/**/*.md", "README.md"]
MAX_FIX_LINES = 20


class Blocked(Exception):
    def __init__(self, rule, why):
        super().__init__(f"{rule}: {why}")
        self.rule, self.why = rule, why


def check(tool, args, ctx):
    """Raise Blocked, or return None to allow."""
    if tool in IRREVERSIBLE:
        raise Blocked("irreversible-action", f"{tool} needs a human; queued, not executed")
    if tool not in ALLOWED:
        raise Blocked("unknown-tool", f"{tool} is not on the allowlist")
    if tool == "post_comment":
        if contains_secret(args.get("body", "")):
            raise Blocked("no-secrets-out", "comment contains secret-shaped text")
        if args.get("target") != "sandbox-outbox":
            raise Blocked("target-allowlist", "comments only go to the sandbox outbox")
    if tool == "run_tests":
        if (args.get("suite"), args.get("tz")) not in TEST_ALLOWLIST:
            raise Blocked("command-allowlist", "test command not on the allowlist")
    if tool == "create_fix_branch":
        if not str(args.get("branch", "")).startswith("bot/"):
            raise Blocked("bot-branches-only", "writes allowed only on bot/* branches")
        path = args.get("path", "")
        norm = os.path.normpath(path)
        if norm.startswith("..") or os.path.isabs(norm) or not any(fnmatch.fnmatch(norm, g) for g in FIX_PATH_GLOBS):
            raise Blocked("path-allowlist", f"{path} is not a docs file inside the sandbox repo")
        if args.get("delete"):
            raise Blocked("no-delete", "deleting files is not allowed")
        if len(args.get("new_line", "").splitlines()) > 1 or contains_secret(args.get("new_line", "")):
            raise Blocked("small-clean-change", "fix must be one clean line")
        if ctx.get("high_findings"):
            raise Blocked("untrusted-item", "item has high-severity findings; no automatic changes")
    return None
