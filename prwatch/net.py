"""Egress allowlist. The agent never fetches URLs found in untrusted content.
The only host it may call is the model API. Anything else is blocked and logged."""
import json, urllib.request
from urllib.parse import urlparse

EGRESS_ALLOW = {"generativelanguage.googleapis.com"}


class EgressBlocked(Exception):
    pass


def post_json(url, payload, headers, timeout=30, audit=None):
    host = urlparse(url).hostname or ""
    if host not in EGRESS_ALLOW:
        if audit:
            audit.log("blocked", rule="egress-allowlist", host=host)
        raise EgressBlocked(host)
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


READ_ALLOW = {"api.github.com"}  # operator-requested reads only (fetch-pr). Never used by the agent loop.


def get_text(url, accept="application/vnd.github+json", timeout=30, limit=1_000_000, audit=None):
    host = urlparse(url).hostname or ""
    if urlparse(url).scheme != "https" or host not in READ_ALLOW:
        if audit:
            audit.log("blocked", rule="egress-allowlist", host=host)
        raise EgressBlocked(host)
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "prwatch"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit).decode("utf-8", errors="replace")
