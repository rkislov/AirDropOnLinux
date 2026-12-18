"""Check the installed GTK application against the nested Wayland compositor."""
import os
import tether
from phone_link import GLib, PhoneLink

app = PhoneLink()
passed = False


def check():
    global passed
    if app.network_busy:
        return True
    if os.getenv("BLUETOOTH_TEST") == "1":
        if app.tabs.get_current_page() != 3:
            app.tabs.set_current_page(3)
            return True
        if not app.phone.get_active_id():
            return True
        assert len(app.phone.get_model()) == 2
        assert app.phone.set_active_id("02:00:00:00:01:00")
        assert app.target.get_active_id() == tether.bindings()[app.phone.get_active_id()]
        assert app.phone.set_active_id("02:00:00:00:01:01")
        assert app.target.get_active_id() == "pan"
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
