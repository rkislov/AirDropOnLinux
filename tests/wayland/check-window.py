"""Check the installed GTK application against the nested Wayland compositor."""
from phone_link import GLib, PhoneLink

app = PhoneLink()
passed = False


def check():
    global passed
    if app.network_busy:
        return True
    display = app.window.get_display()
    assert display.__gtype__.name == "GdkWaylandDisplay", display
    assert app.window.get_mapped()
    assert len(app.marked) == 2, app.network_status.get_text()
    assert len(app.wifi.get_model()) == 2
    print("GTK", display.get_name(), "– two marked profiles", flush=True)
    passed = True
    app.window.destroy()
    return False


GLib.timeout_add(300, check)
GLib.timeout_add_seconds(12, app.quit)
app.run([])
assert passed
