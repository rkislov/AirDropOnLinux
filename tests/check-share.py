"""Run under Xvfb with a private session bus and the installed RPM."""
from pathlib import Path
import tempfile

from phone_link import GLib, Gtk, Gio, PhoneLink
from sharing import local_files

app = PhoneLink(watch=True)
notices = []
app.send_notification = lambda key, notice: notices.append(key)
app.withdraw_notification = lambda key: None
app.refresh_network = lambda: None
passed = False
step = 0


def check():
    global passed, step
    if step == 0:
        assert app.window is None
        app.nearby_changed(["Pixel 9"], ["Pixel 9"])
        assert "nearby" in notices
        Gio.Subprocess.new(["alt-phone-link", "--", *paths], Gio.SubprocessFlags.NONE)
        step = 1
        return True
    if step == 1:
        dialogs = [w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog)]
        if not dialogs:
            return True
        dialogs[0].response(1)
        assert app.pending == paths and not app.processes
        assert app.tabs.get_current_page() == 1
        app.set_pending([])
        app.do_open([Gio.File.new_for_path(path) for path in paths], len(paths), "")
        step = 2
        return True
    if step == 2:
        import tether
        tether.phones = lambda: []
        dialog, = [w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog)]
        dialog.response(2)
        chooser, = [w for w in Gtk.Window.list_toplevels() if w.get_title() == "Передача на Android"]
        assert app.tabs.get_current_page() == 2 and not app.processes
        assert not chooser.get_widget_for_response(Gtk.ResponseType.ACCEPT).get_sensitive()
        chooser.response(Gtk.ResponseType.CANCEL)
        app.processes["receive"] = object()
        app.owly_event("receive", app.processes["receive"], {"event": "received", "paths": paths})
        app.processes.clear()
        assert "receive" in notices
        app.window.destroy()
        passed = True
        app.quit()
    return False


with tempfile.TemporaryDirectory() as directory:
    paths = [str(Path(directory) / name) for name in ("отчёт 1.txt", "-$two & #.txt")]
    for path in paths:
        Path(path).touch()
    assert local_files([Gio.File.new_for_path(directory)]) == [directory]
    for item in (Gio.File.new_for_uri("smb://example/test"),):
        try:
            local_files([item])
        except ValueError:
            pass
        else:
            raise AssertionError("Expected a non-local file or directory to be rejected")
    GLib.timeout_add(200, check)
    GLib.timeout_add_seconds(8, app.quit)
    app.run([])
    assert passed
