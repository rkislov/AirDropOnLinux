import json
import os
import signal
import subprocess
from threading import Thread

from gi.repository import GLib


class OwlyProcess:
    def __init__(self, args, event, finished):
        self.process = subprocess.Popen(
            ["owly", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            start_new_session=True,
        )
        self.diagnostic = ""
        stderr_reader = Thread(target=self._read_stderr, daemon=True)
        stderr_reader.start()
        Thread(target=self._read, args=(event, finished, stderr_reader), daemon=True).start()

    def _read_stderr(self):
        for line in self.process.stderr:
            if line.strip():
                self.diagnostic = line.strip()[:500]

    def _read(self, event, finished, stderr_reader):
        for line in self.process.stdout:
            try:
                payload = json.loads(line)
            except ValueError:
                if line.strip():
                    self.diagnostic = line.strip()[:500]
                continue
            if isinstance(payload, dict):
                GLib.idle_add(event, self, payload)
        code = self.process.wait()
        stderr_reader.join()
        self.process.stdin.close()
        self.process.stdout.close()
        self.process.stderr.close()
        GLib.idle_add(finished, self, code, self.diagnostic)

    def answer(self, request_id, accept):
        self.process.stdin.write(json.dumps({"id": request_id, "accept": accept}) + "\n")
        self.process.stdin.flush()

    def stop(self):
        if self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
