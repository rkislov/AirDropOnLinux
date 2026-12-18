"""Run under Xvfb on a private session bus, with a temporary HOME."""
import socket
import tempfile
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

from phone_link import GLib, Gtk, PhoneLink
import direct

app = PhoneLink(watch=True)
app.refresh_network = lambda: None
app.send_notification = app.withdraw_notification = lambda *a: None
inbox = SimpleNamespace(peer=lambda *_: "02:00:00:00:01:02", active=True)
saved = []
directory = tempfile.TemporaryDirectory()
root = Path(directory.name)
source = root / "тест.txt"
source.write_text("test data")


def send():
    with client:
        with patch.object(direct.FileLink, 'negotiate',
                          lambda self: self.sock.sendall(b'B') if self.sock is client else negotiate(self)):
            saved.append(direct.send(client, [source]))


def respond():
    for window in Gtk.Window.list_toplevels():
        if isinstance(window, Gtk.MessageDialog) and window.get_visible():
            window.response(Gtk.ResponseType.ACCEPT)
            return False
    return True


def start():
    app.incoming(inbox, None, server)
    Thread(target=send, daemon=True).start()
    GLib.timeout_add(100, respond)
    return False


def done():
    if inbox.active or not saved:
        return True
    app.quit()
    return False


negotiate = direct.FileLink.negotiate
client, server = socket.socketpair()
GLib.timeout_add(100, start)
GLib.timeout_add(100, done)
GLib.timeout_add_seconds(8, app.quit)
with patch.object(GLib, "get_user_special_dir", return_value=str(root)):
    app.run([])
assert saved == [1] and (root / "Phone Link" / source.name).read_text() == "test data"
directory.cleanup()
print("GTK inbox OK")
