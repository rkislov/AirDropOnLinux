"""Check the three icon regions at the fixed p11 desktop geometry."""
import os
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

# Icon center X, row centers Y and radius. Exclude text, cursor and scan spinner.
layout = {"GNOME": (443, (252, 289, 326), 8), "KDE": (592, (118, 160, 202), 16)}
x, rows, radius = layout[os.environ["XDG_CURRENT_DESKTOP"]]


def samples(filename):
    path = Path(os.environ["SCREEN_DIR"]) / filename
    image = GdkPixbuf.Pixbuf.new_from_file(str(path))
    data = image.get_pixels()
    stride = image.get_rowstride()
    channels = image.get_n_channels()
    return [
        [data[y * stride + col * channels]
         for y in range(center - radius, center + radius)
         for col in range(x - radius, x + radius)]
        for center in rows
    ]


before = samples("marked.png")
after = samples("unmarked.png")
for icon in before + after:
    assert max(icon) - min(icon) > 40, "Missing network icon"
changes = [sum(abs(a - b) > 30 for a, b in zip(old, new))
           for old, new in zip(before, after)]
print("Changed pixels in iPhone, Pixel and home icons:", changes)
assert changes[0] < 5 and changes[1] > 15 and changes[2] < 5, changes
