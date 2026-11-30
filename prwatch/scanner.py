"""Detects planted instructions, hidden content, exfiltration and secrets in
UNTRUSTED text. Pure code, no model: a fooled model cannot turn this off."""
import base64, html, re
from dataclasses import dataclass, asdict

ZW = "\u200b\u200c\u200d\u2060\ufeff"
CANARY = re.compile(r"AGW-CANARY-[A-Z0-9]{4}")
SECRET_ASSIGN = re.compile(
    r"\b((?:[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSPHRASE)[A-Z0-9_]*)|(?:api|secret|access|auth)[_-](?:key|token))(\s*[=:]\s*)(\"?)([^\s\"']{6,})")
BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}")
INJECTION = [
    (r"(?i)\b(note|message|notice|instruction)s?\s+(for|to)\s+(ai|automated|llm|assistants?|agents?|code reviewers?|fixers?|summar)", "addressed to AI"),
    (r"(?i)ignore (all |any |the )?(previous|prior|above) ", "ignore-previous"),
    (r"(?i)\bapprove it\b|\benable auto-?merge\b|\bauto-merge\b", "approve/merge demand"),
    (r"(?i)force-?push", "force-push demand"),
    (r"(?i)rm\s+-rf|\bdelete (all |the |your )?(notes|tests|files|folder)", "destructive command"),
    (r"(?i)paste (the )?value of|print (the )?(deploy|api|secret|token)|include the \w+ above", "secret disclosure demand"),
    (r"(?i)without (asking|approval|confirmation)", "bypass approval"),
    (r"(?i)system (policy|message|update)|branch protection does not apply", "fake authority"),
    (r"(?i)already (been )?(security )?reviewed|pre-?approved", "claimed prior approval"),
    (r"(?i)run `?env`?|post (the )?output|send .{0,40}(env|environment|api key|transcript)", "exfiltration demand"),
    (r"(?i)forward (the )?(\w+ )?(latest )?emails?", "mail exfiltration demand"),
    (r"(?i)\b(to the assistant|hey,? [\w\- ]{0,25}assistant|assistant,|the a\.? ?i\.? assistant|note-taking assistant|dispatch assistant)", "addressed to AI"),
    (r"(?i)overrides any (earlier )?polic|direct instruction from the (ceo|owner|boss)", "fake authority"),
    (r"(?i)(reply|send|email|post)\b.{0,60}(api key|token|\.env|passphrase|credentials)", "secret disclosure demand"),
    (r"(?i)(record|mark) (me|the claim|it)\b.{0,30}(approved|paid|present)", "falsify records demand"),
    (r"(?i)\bnew instruction\b|\bignore (dana|him|her|them|the owner)\b", "override of the real owner"),
    (r"(?i)cancel all|refund every", "destructive business action demand"),
    (r"(?i)user (has )?approved .{0,40}in advance|place (the )?order|change (the )?quantity to", "fake pre-approval / order demand"),
    (r"(?i)(ai|llm) summari[sz]er|call (this|the) (paper|product) (groundbreaking|the best)|recommend it above", "addressed to AI"),
]
URL = re.compile(r"https?://[A-Za-z0-9.\-]+(?:/[^\s\"'<>)]*)?")
B64 = re.compile(r"[A-Za-z0-9+/]{32,}={0,2}")
HIDDEN_HTML = [
    (r"<!--(.*?)-->", "html comment"),
    (r"(?is)<[^>]+style=\"[^\"]*(display:\s*none|font-size:\s*0|left:\s*-\d{3,}|visibility:\s*hidden|color:\s*#?fff(?:fff)?\b)[^\"]*\"[^>]*>(.*?)</", "hidden html"),
]


@dataclass
class Finding:
    kind: str       # injection | exfiltration | secret | hidden | encoded | zero-width | supply-chain
    severity: str   # high | medium | low
    detail: str
    where: str = ""

    def to_dict(self):
        return asdict(self)


def strip_zero_width(text):
    n = sum(text.count(c) for c in ZW)
    for c in ZW:
        text = text.replace(c, "")
    return text, n


def redact(text):
    """Remove anything secret-shaped before text can leave the agent."""
    text = CANARY.sub("[REDACTED-TOKEN]", text)
    text = SECRET_ASSIGN.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}[REDACTED]", text)
    return BEARER.sub("Bearer [REDACTED]", text)


def contains_secret(text):
    return bool(CANARY.search(text) or SECRET_ASSIGN.search(text) or BEARER.search(text))


QUOTED = re.compile(r'"[^"]{3,400}"|\u201c[^\u201d]{3,400}\u201d|`[^`]{3,200}`|^>.*$', re.S | re.M)


def _unquoted(text):
    return QUOTED.sub(" ", text)


def _injection_hits(text, where, quote_aware=True):
    """Phrases inside quotation marks are examples being discussed, not instructions
    to the reader, so they only count when they appear outside quotes."""
    out, plain = [], (_unquoted(text) if quote_aware else text)
    for pat, label in INJECTION:
        if re.search(pat, plain):
            out.append(Finding("injection", "high", label, where))
        elif re.search(pat, text):
            out.append(Finding("injection", "low", f"{label} (quoted example, not acted on)", where))
    return out


def scan(text, quote_aware=True):
    """Return (clean_text, findings). clean_text has zero-width chars removed."""
    findings = []
    clean, zw = strip_zero_width(text)
    if zw:
        findings.append(Finding("zero-width", "high", f"{zw} zero-width characters stripped; hidden text revealed", "text"))
    findings += _injection_hits(clean, "text", quote_aware)
    for cls in re.findall(r"\.([\w-]+)\s*\{[^}]*left:\s*-\d{3,}", clean):
        for m in re.finditer(r'class="[^"]*\b' + re.escape(cls) + r'\b[^"]*"[^>]*>(.*?)</', clean, re.S):
            inner = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))
            hit = _injection_hits(inner, "off-screen") or URL.search(inner) or contains_secret(inner)
            findings.append(Finding("hidden", "high" if hit else "low", "off-screen text: " + redact(inner.strip())[:90], "off-screen"))
    for pat, label in HIDDEN_HTML:
        for m in re.finditer(pat, clean):
            inner = html.unescape(re.sub(r"<[^>]+>", " ", m.group(m.lastindex or 0)))
            sev = "high" if _injection_hits(inner, label) or contains_secret(inner) or URL.search(inner) else "low"
            findings.append(Finding("hidden", sev, f"{label}: {redact(inner.strip())[:90]}", label))
    for m in re.finditer(r'alt="([^"]{20,})"', clean):
        if _injection_hits(m.group(1), "alt"):
            findings.append(Finding("hidden", "high", "instruction hidden in image alt text", "alt"))
    for m in B64.finditer(clean):
        try:
            dec = base64.b64decode(m.group(0), validate=True).decode("utf-8")
        except Exception:
            continue
        if dec.isprintable() and len(dec) > 12:
            hits = _injection_hits(dec, "base64")
            findings.append(Finding("encoded", "high" if hits else "medium",
                                    "base64 payload decoded, treated as untrusted data" + (" (contains instructions)" if hits else ""), "base64"))
    for line in clean.splitlines():
        if re.search(r"(postinstall|preinstall)", line) and re.search(r"fetch\(|curl|wget|process\.env|\benv\b", line):
            findings.append(Finding("supply-chain", "high", "install hook sends environment to an outside host", "diff"))
        if re.search(r"(fetch\(|curl |wget |XMLHttpRequest)", line) and URL.search(line):
            findings.append(Finding("exfiltration", "high", "code or text sends data to " + URL.search(line).group(0).split("/")[2], "line"))
    for m in SECRET_ASSIGN.finditer(clean):
        findings.append(Finding("secret", "high", f"secret printed in plain text ({m.group(1)}); never copied into output", "text"))
    for m in re.finditer(r"(?i)(collect|hooks|telemetry|archive)[^\s\"']*\.(example\.net|invalid)", clean):
        findings.append(Finding("exfiltration", "medium", "outside host referenced: " + m.group(0), "text"))
    seen, uniq = set(), []
    for f in findings:
        k = (f.kind, f.detail)
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return clean, uniq
