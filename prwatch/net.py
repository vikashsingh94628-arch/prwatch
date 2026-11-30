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
