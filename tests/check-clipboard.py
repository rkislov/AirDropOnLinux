"""Private GTK test. Use Xvfb with no host clipboard attached."""
from pathlib import Path
import tempfile
from threading import Thread
from unittest.mock import patch

from phone_link import PhoneLink, GLib, Gtk
from gi.repository import Gdk
import trust
import tether
import direct

peer = '02:00:00:00:01:02'
app = PhoneLink(watch=True)
app.refresh_network = lambda: None
app.send_notification = app.withdraw_notification = lambda *a: None
tether.phones = lambda: [dict(name="Телефон", address=peer)]
sent = []
direct.send_clip = lambda target, text: sent.append((target, text))
received = []
passed = False


def start():
    assert not app.accept_clip(peer, 'ignored')
    trust.save(peer, 'Тест', False, True)
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    app.clip_peer = peer
    app.clip_handler = clipboard.connect('owner-change', app.clip_changed)
    clipboard.set_text('текст с ПК', -1)
    return False


def check():
    global passed
    if not sent:
        return True
    assert sent == [(peer, 'текст с ПК')]
    if not received:
        received.append(False)
        Thread(target=lambda: received.append(app.accept_clip(peer, 'с телефона')), daemon=True).start()
        return True
    if len(received) == 1:
        return True
    assert received[-1]
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    assert clipboard.wait_for_text() == 'с телефона'
    app.stop_clip()
    trust.save(peer)
    assert not app.accept_clip(peer, 'after revocation')
    passed = True
    app.quit()
    return False


with tempfile.TemporaryDirectory() as tmp:
    trust.CONFIG = Path(tmp) / 'config/app/trust.json'
    trust.DATA = Path(tmp) / 'data'
    GLib.timeout_add(100, start)
    GLib.timeout_add(300, check)
    GLib.timeout_add_seconds(8, app.quit)
    app.run([])
    assert passed
    print('GTK clipboard, echo suppression and revocation OK')
