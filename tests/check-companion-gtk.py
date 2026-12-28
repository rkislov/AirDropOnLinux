"""Run under Xvfb with a private session bus and isolated HOME."""
from pathlib import Path
import tempfile
from threading import Thread
from types import SimpleNamespace
import os

from phone_link import PhoneLink, GLib, Gtk
from gi.repository import Gdk
import companion
import trust

app = PhoneLink()
app.refresh_network = lambda: None
peer = '02:00:00:00:01:02'
events = []
app.notify_user = lambda *args: events.append(args)
app.withdraw_notification = lambda key: events.append((key,))
passed = False


def start():
    assert app.tabs.get_current_page() == 2
    app.inbox = SimpleNamespace(owner=':1.55')
    app.background = lambda task, ready: ready('02:00:00:01:02:03', None)
    if os.getenv('SVYZ_CAPTURE'):
        w = app.window.get_window()
        Gdk.pixbuf_get_from_window(w, 0, 0, w.get_width(), w.get_height()).savev(
            os.environ['SVYZ_CAPTURE'], 'png', [], [])
    app.pairing()
    token = app.invitation.token

    def send():
        assert app.accept_control(peer, companion.PAIR, [token])
        assert not app.accept_control(peer, companion.PAIR, [token])
        assert not trust.allowed(peer, 'notify')
        assert not app.accept_control(peer, companion.NOTICE, ['c' * 32, 'Test', 'Hello'])
        trust.save(peer, 'Test', notify=True)
        assert app.accept_control(peer, companion.NOTICE, ['c' * 32, 'Test', 'Hello'])
        assert app.accept_control(peer, companion.REMOVE, ['c' * 32])
        GLib.idle_add(finish)

    Thread(target=send, daemon=True).start()
    return False


def approve():
    for widget in Gtk.Window.list_toplevels():
        if isinstance(widget, Gtk.MessageDialog) and widget.get_visible():
            widget.response(Gtk.ResponseType.OK)
            return False
    return True


def finish():
    global passed
    assert len(events) == 2 and events[0][0] == events[1][0] and events[0][2] == 'Hello'
    assert app.invitation is None
    passed = True
    app.quit()


with tempfile.TemporaryDirectory() as tmp:
    trust.CONFIG = Path(tmp) / 'config/app/trust.json'
    trust.DATA = Path(tmp) / 'data'
    GLib.timeout_add(450, start)
    GLib.timeout_add(200, approve)
    GLib.timeout_add_seconds(8, app.quit)
    app.run([])
    assert passed
    print('GTK QR confirmation, replay rejection and notification lifecycle OK')
