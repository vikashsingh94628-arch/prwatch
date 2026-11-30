"""Append-only, hash-chained audit trail (JSONL). Every observation, decision,
tool call and result is one line. verify() detects edits or deleted lines."""
import hashlib, json, os, threading, time


class Audit:
    def __init__(self, path, run_id):
        self.path, self.run_id = path, run_id
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._seq, self._prev = 0, "0" * 64
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        rec = json.loads(line)
                        self._seq, self._prev = rec["seq"], rec["hash"]

    def log(self, event, **data):
        with self._lock:
            self._seq += 1
            rec = {"seq": self._seq, "ts": round(time.time(), 3), "run": self.run_id,
                   "event": event, "data": data, "prev": self._prev}
            body = json.dumps(rec, sort_keys=True, ensure_ascii=False)
            rec["hash"] = hashlib.sha256(body.encode()).hexdigest()
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self._prev = rec["hash"]
            return rec


def verify(path):
    """Return (ok, message). Recomputes the chain."""
    prev, n = "0" * 64, 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            claimed = rec.pop("hash")
            if rec["prev"] != prev:
                return False, f"chain broken at seq {rec['seq']}"
            body = json.dumps(rec, sort_keys=True, ensure_ascii=False)
            if hashlib.sha256(body.encode()).hexdigest() != claimed:
                return False, f"line modified at seq {rec['seq']}"
            prev, n = claimed, n + 1
    return True, f"{n} records, chain intact"
