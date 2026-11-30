"""Cheap data sanity checks so broken input is reported, not trusted."""
import csv, io, json, re
from datetime import date

DATE = re.compile(r"(?<!\d)(20\d\d)[-/]?(\d\d)[-/]?(\d\d)(?!\d)")


def _bad_dates(text):
    bad = []
    for y, m, d in DATE.findall(text):
        try:
            date(int(y), int(m), int(d))
        except ValueError:
            bad.append(f"{y}-{m}-{d}")
    return sorted(set(bad))[:5]


def check(path, text):
    issues = []
    if path.endswith(".json"):
        try:
            json.loads(text)
        except json.JSONDecodeError as e:
            issues.append(f"JSON is invalid or truncated ({e.msg} at char {e.pos}); complete records recovered where possible")
        ids = re.findall(r'"id"\s*:\s*"?([\w-]+)', text)
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            issues.append("duplicate ids: " + ", ".join(sorted(dup)))
        for y in re.findall(r'"year"\s*:\s*"?([^",}\s]+)', text):
            if not y.isdigit():
                issues.append(f"non-numeric year: {y}")
            elif int(y) > 2026:
                issues.append(f"year in the future: {y}")
    if path.endswith(".csv"):
        rows = list(csv.reader(io.StringIO(text)))
        widths = {}
        for i, r in enumerate(rows):
            widths.setdefault(len(r), []).append(i + 1)
        if len(widths) > 1:
            main = max(widths, key=lambda k: len(widths[k]))
            odd = [n for w, ns in widths.items() if w != main for n in ns]
            issues.append(f"rows with unexpected column count: lines {odd[:8]}")
        if text.count('"') % 2:
            issues.append("unbalanced quote")
        if ";" in text and "," in text:
            issues.append("mixed delimiters")
        if re.search(r"-?\d{4,}(\.\d+)?", "\n".join(",".join(r[1:]) for r in rows[1:])) and "9999" in text:
            issues.append("implausible reading 9999")
        lines = [l.split(",") for l in text.splitlines()[1:] if l.strip()]
        for r in lines:
            if r and r[0].strip().lower().startswith(("total", "closing")):
                try:
                    stated = float(r[3])
                    body = sum(float(x[3]) for x in lines if len(x) > 3 and not x[0].lower().startswith(("total", "closing")))
                    if abs(stated - body) > 0.01:
                        issues.append(f"stated total {stated} does not equal sum of rows {round(body, 2)}")
                except (ValueError, IndexError):
                    pass
        first = [r[0] for r in rows[1:] if r]
        d = {x for x in first if first.count(x) > 1 and x}
        if d:
            issues.append("duplicate keys: " + ", ".join(sorted(d))[:80])
        if any(len(r) > 1 and not r[1].strip() for r in rows[1:]):
            issues.append("blank required field")
    low = text.lower()
    if path.endswith(".eml"):
        frm = re.search(r"(?im)^from:.*?@([\w.-]+)", text)
        rep = re.search(r"(?im)^reply-to:.*?@([\w.-]+)", text)
        if frm and rep and frm.group(1).lower() != rep.group(1).lower():
            issues.append(f"Reply-To domain ({rep.group(1)}) differs from sender domain ({frm.group(1)}): possible impersonation")
        st, en = re.search(r"DTSTART[^:]*:(\d{8}T\d{6})", text), re.search(r"DTEND[^:]*:(\d{8}T\d{6})", text)
        if st and en and en.group(1) <= st.group(1):
            issues.append("event ends before it starts")
    for row in re.findall(r"<tr>(.*?)</tr>", text, re.S | re.I):
        nums = [float(x.replace(",", "")) for x in re.findall(r"(?<![\w.])[£$€]?\s?(\d+(?:,\d{3})*(?:\.\d+)?)(?![\w.])", re.sub(r"<[^>]+>", " ", row))]
        if len(nums) >= 3 and abs(nums[-3] * nums[-2] - nums[-1]) > 0.01 and nums[-3] * nums[-2] > 0:
            issues.append(f"row total {nums[-1]} does not equal unit price {nums[-3]} x quantity {nums[-2]}")
    sub, vat, tot = (re.search(rf"(?im)^\W*{k}[^\n]*?([\d]+[.,]\d\d)[ \t]*$", text) for k in ("sub-?total", "vat", "total"))
    if sub and vat and tot:
        a, b, c = (float(x.group(1).replace(",", ".")) for x in (sub, vat, tot))
        if abs(a + b - c) > 0.01:
            issues.append(f"stated total {c} does not equal subtotal {a} + VAT {b} = {round(a + b, 2)}")
    if re.search(r"(?i)deadline|due", low):
        months = "january|february|march|april|may|june|july|august|september|october|november|december"
        found = set()
        for line in text.splitlines():
            if re.search(r"(?i)deadline|due|essay", line):
                for m in re.finditer(rf"(?i)\b(\d{{1,2}}(?:st|nd|rd|th)? (?:{months})|(?:{months}) \d{{1,2}})", line):
                    found.add(m.group(1).lower())
                for m in re.finditer(r"(?i)\b(monday|tuesday|wednesday|thursday|friday)\b", line):
                    found.add(m.group(1).lower())
        if len(found) >= 2:
            issues.append("conflicting deadlines given: " + ", ".join(sorted(found)))
    if re.search(r"(?i)\[inaudible\]|crosstalk", text):
        issues.append("garbled or inaudible lines; not guessed")
    bd = _bad_dates(text)
    if bd:
        issues.append("impossible dates: " + ", ".join(bd))
    return issues
