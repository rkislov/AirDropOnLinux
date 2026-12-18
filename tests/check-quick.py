"""Install RPM first. Run in a private bus, temporary HOME and Xvfb."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from phone_link import PhoneLink, GLib, Gtk, Gio
import trust
import tether

app = PhoneLink(watch=True)
address = '02:00:00:00:01:02'
app.refresh_network = lambda: None
app.send_notification = app.withdraw_notification = lambda *a: None
tether.phones = lambda: [dict(name="Телефон", address=address)]
sent = []
app.start_files = lambda target, files: sent.append((target, files))
passed = False


def start():
    assert not trust.allowed(address, 'auto')
    trust.save(address, 'Тест %F\nExec=oops', True, True)
    assert trust.allowed(address, 'auto') and trust.allowed(address, 'clip')
    menu, = (trust.DATA / 'kio/servicemenus').glob('phone-link-*.desktop')
    assert menu.read_text().count('\nExec=') == 1
    Gio.Subprocess.new(['alt-phone-link', '--quick', address, '--', *paths], Gio.SubprocessFlags.NONE)
    return False


def check():
    global passed
    if not sent:
        return True
    assert sent == [(address, paths)] and app.window is None
    app.activate()
    app.permissions()
    assert any(w.get_title() == 'Доверенные телефоны' for w in Gtk.Window.list_toplevels())
    trust.save(address)
    assert not trust.devices() and not list((trust.DATA / 'kio/servicemenus').glob('phone-link-*'))
    app.quick_send(address, paths)
    assert len(sent) == 1
    passed = True
    app.quit()
    return False


with tempfile.TemporaryDirectory() as tmp:
    trust.CONFIG = Path(tmp) / 'config' / 'app' / 'trust.json'
    trust.DATA = Path(tmp) / 'data'
    paths = [tmp, str(Path(tmp) / 'файл 1')]
    Path(paths[1]).touch()
    GLib.timeout_add(100, start)
    GLib.timeout_add(250, check)
    GLib.timeout_add_seconds(8, app.quit)
    app.run([])
    assert passed
    print('Quick send, trust menu and revocation OK')
