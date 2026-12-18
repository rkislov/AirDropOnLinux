"""Capture GTK pages with demo names under Xvfb."""
from phone_link import PhoneLink, GLib
from gi.repository import Gdk

app = PhoneLink()
app.refresh_network = lambda: None
app.nearby_changed = lambda *_: None
pages = iter(["hotspot", "airdrop", "quick-share"])


def capture():
    path = next(pages)
    window = app.window.get_window()
    image = Gdk.pixbuf_get_from_window(window, 0, 0, window.get_width(), window.get_height())
    image.savev(f"/tmp/{path}.png", "png", [], [])
    if path == "quick-share":
        app.quit()
        return False
    app.window.get_child().next_page()
    return True


def setup(*_):
    app.nearby = ["iPhone", "Pixel 9"]
    app.show_nearby()
    app.marked.add("demo")
    app.wifi.append("demo", "iPhone  ·  авто")
    app.wifi.set_active(0)
    app.receivers.append("demo", "iPhone")
    app.receivers.set_active(0)
    app.airdrop_status.set_text("Выберите получателя.")
    app.receiver_ready = True
    app.update_airdrop_controls()
    app.radio_button.set_label("Выключить AirDrop")
    GLib.timeout_add(650, capture)


app.connect_after("activate", setup)
app.run([])
