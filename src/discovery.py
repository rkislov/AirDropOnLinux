"""Recognize phone hotspots without changing saved profiles or connecting."""
from pathlib import Path
import re
import time

PATTERN = re.compile(Path(__file__).with_name("phone.pattern").read_text().strip(), re.I)


def is_phone(ssid, override=None):
    if override in ("yes", "no"):
        return override == "yes"
    return bool(PATTERN.search(ssid))


class Arrivals:
    """Coalesce access points by SSID and suppress brief radio dropouts."""
    def __init__(self):
        self.visible = set()
        self.last = {}

    def update(self, names, now=None):
        now = time.monotonic() if now is None else now
        names = set(names)
        self.last = {name: seen for name, seen in self.last.items() if now - seen < 300}
        new = names - self.visible - self.last.keys()
        self.visible = names
        self.last.update(dict.fromkeys(names, now))
        return sorted(new)
