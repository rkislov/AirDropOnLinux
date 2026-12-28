"""Run in a private Xvfb session. No real clipboard or video device required."""
from pathlib import Path
import socket
import struct
import tempfile
from threading import Thread
from unittest.mock import patch

from phone_link import PhoneLink, GLib, Gtk
from gi.repository import Gdk, GdkPixbuf
import direct
import exchange
import trust
import webcam

peer = '02:00:00:00:11:12'
url = 'https://example.org/article'
for invalid in ('file:///etc/hosts', 'javascript:foo', 'https://user@fake.com',
                'https://a\nb', 'https://[bad', 'https://x:bad', 'https://a\\b', 'текст'):
    assert not exchange.web_link(invalid)
assert exchange.web_link(url)

source = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 320, 240)
source.fill(0x15a390ff)
png = exchange.png_bytes(source)
for magic, body, header in [(b'PLCI', png, '!I'), (b'SVH1', url.encode(), '!H')]:
    a, b = socket.socketpair()
    with a, b:
        a.sendall(magic + struct.pack(header, len(body)) + body)
        direct.receive(b, None, None, clipboard=lambda p, v: v == png,
                       handoff=lambda p, v: v == url)
        assert a.recv(1) == b'K'
for bad in (b'PLCI' + struct.pack('!I', direct.PNG_LIMIT+1),
            b'PLCI' + struct.pack('!I', len(png)) + png[:16] + b'\xff'*4 + png[20:]):
    a, b = socket.socketpair()
    with a, b:
        a.sendall(bad)
        try:
            direct.receive(b, None, None)
        except ValueError:
            continue
        raise AssertionError('unsafe PNG accepted')

jpeg = bytes(source.save_to_bufferv('jpeg', [], [])[1])
frames = []
a, b = socket.socketpair()
with a, b:
    for turn in range(4):
        data = bytes([turn]) + jpeg
        a.sendall((b'B' if turn == 0 else b'') + struct.pack('!I', len(data)) + data)
    webcam.stream(b, lambda: len(frames) < 4, lambda image, transport: frames.append(image))
    assert direct.read(a, 8) == b'SVC1KKKK'
assert all(len(frame.get_pixels()) == webcam.SIZE for frame in frames)
assert frames[0].get_pixels()[0] and not frames[1].get_pixels()[0]


def ioctl(fd, request, buf):
    if request == 0x80685600:
        buf[:13] = b'v4l2 loopback'
    else:
        assert len(buf) == 208 and buf[16:20] == b'RGB3'


with patch.object(webcam.fcntl, 'ioctl', ioctl):
    output = webcam.Output('/dev/null')
    output.write(frames[0])
    output.close()
print('Camera handshake, four rotations, V4L2 format and PNG limits OK')

app = PhoneLink()
app.refresh_network = lambda: None
app.send_notification = app.withdraw_notification = lambda *a: None
passed = False
received = []
sent = []
direct.send_clip = lambda target, payload: sent.append(payload)
exchange.tether.phones = lambda: [dict(name='phone', address=peer)]


def start():
    trust.save(peer, 'Телефон', clip=True)
    assert not app.accept_clip(peer, png)
    trust.save(peer, 'Телефон', images=True)
    app.camera.reload()
    app.tabs.set_current_page(6)
    board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    app.clip_peer = peer
    app.clip_handler = board.connect('owner-change', app.clip_changed)
    Thread(target=lambda: received.append(app.accept_clip(peer, png)), daemon=True).start()


def check():
    global passed
    if not received:
        return True
    board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    if len(received) == 1:
        assert received == [True] and not sent
        assert board.wait_for_image().get_width() == 320
        received.append(True)
        source.fill(0xf26827ff)
        board.set_image(source)
        return True
    if not sent:
        return True
    assert sent == [exchange.png_bytes(source)]
    app.stop_clip()
    if len(received) == 2:
        assert app.accept_handoff(peer, url)
        received.append(True)
        return True
    assert app.handoff
    app.handoff.response(Gtk.ResponseType.APPLY)
    assert board.wait_for_text() == url
    trust.save(peer)
    assert not app.accept_handoff(peer, url)
    assert not app.accept_clip(peer, png)
    passed = True
    app.quit()
    return False


with tempfile.TemporaryDirectory() as tmp:
    trust.CONFIG = Path(tmp) / 'config/app/trust.json'
    trust.DATA = Path(tmp) / 'data'
    GLib.timeout_add(200, start)
    GLib.timeout_add(500, check)
    GLib.timeout_add_seconds(8, app.quit)
    app.run([])
    assert passed
    print('GTK image clipboard, echo suppression, handoff, revocation OK')
