"""Run only in an isolated session with one disposable, marked Wi-Fi profile."""
from network import wifi_profiles
from phone_link import PhoneLink, GLib, Gtk

profile, = wifi_profiles()
if profile.name != "TestPhone" or not profile.marked:
    raise RuntimeError("Expected one disposable, marked TestPhone profile")
app = PhoneLink()
expected = [True, False, True]
passed = False


class Sender:
    declined = False

    def answer(self, request_id, accept):
        self.declined = request_id == 22 and not accept


def test():
    global passed
    if app.network_busy:
        return True
    assert app.wifi.get_active_id() == profile.uuid
    assert app.untag_button.get_sensitive() == expected.pop(0)
    if expected:
        app.mark_hotspot(expected[0])
        return True

    app.keep_running.set_active(True)
    app.receiver_ready = True
    assert app.hide_receiver()
    assert not app.window.get_visible()
    sender = Sender()
    app.prompt_transfer(sender, {"id": 22, "sender": "Test", "items": ["demo.txt"]})
    assert app.window.get_visible()
    app.prompts[22].response(Gtk.ResponseType.CANCEL)
    assert sender.declined and not app.prompts
    app.stop_airdrop()
    assert not app.receiver_ready and not app.hide_receiver()
    passed = True
    app.window.destroy()
    return False


GLib.timeout_add(300, test)
GLib.timeout_add_seconds(12, app.quit)
app.run([])
assert passed
