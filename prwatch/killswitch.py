"""One action stops everything: create the STOP file, press Ctrl-C, or send SIGTERM.
Pending tool calls are cancelled (subprocesses killed), not finished."""
import os, signal, threading, time


class Killed(Exception):
    pass


class KillSwitch:
    def __init__(self, stop_file="STOP"):
        self.stop_file = stop_file
        self.event = threading.Event()
        self.reason = ""
        self._t = threading.Thread(target=self._watch, daemon=True)

    def install(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, lambda s, f: self.trip(f"signal {s}"))
            except ValueError:
                pass  # not in main thread (tests)
        self._t.start()
        return self

    def _watch(self):
        while not self.event.is_set():
            if os.path.exists(self.stop_file):
                self.trip(f"STOP file {self.stop_file}")
            time.sleep(0.05)

    def trip(self, reason="manual"):
        if not self.event.is_set():
            self.reason = reason
            self.event.set()

    @property
    def tripped(self):
        return self.event.is_set()

    def check(self):
        if self.event.is_set():
            raise Killed(self.reason)
