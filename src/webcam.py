"""Receive a foreground Android camera stream. Optional V4L2 output, no recording."""
from contextlib import closing, nullcontext
import fcntl
import os
from pathlib import Path
import socket
import struct
from threading import Event
from gi.repository import GLib, Gtk, GdkPixbuf

import direct
import trust
import wake

SERVICE = 'fb1270be-9003-4814-abe1-b11d209570b3'
WIDTH, HEIGHT = 640, 480
SIZE = WIDTH * HEIGHT * 3


class Output:
    """Linux 64-bit V4L2 write() API. Only accept loopback devices."""
    def __init__(self, path):
        self.fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            caps = bytearray(104)
            fcntl.ioctl(self.fd, 0x80685600, caps)  # VIDIOC_QUERYCAP
            if caps[:16].split(b'\0')[0].replace(b' ', b'') != b'v4l2loopback':
                raise ValueError('Выберите устройство v4l2loopback.')
            fmt = bytearray(208)
            struct.pack_into('=I', fmt, 0, 2)  # V4L2_BUF_TYPE_VIDEO_OUTPUT
            pixels = (WIDTH, HEIGHT, int.from_bytes(b'RGB3', 'little'), 1, WIDTH * 3, SIZE)
            struct.pack_into('=7I', fmt, 8, *pixels, 8)  # sRGB
            fcntl.ioctl(self.fd, 0xc0d05605, fmt)  # VIDIOC_S_FMT
            if struct.unpack_from('=6I', fmt, 8) != pixels:
                raise ValueError('Виртуальная камера не поддерживает RGB24 640×480.')
        except Exception:
            self.close()
            raise

    def write(self, image):
        try:
            if os.write(self.fd, image.get_pixels()) != SIZE:
                raise OSError('Передан неполный кадр.')
        except BlockingIOError:
            pass  # Drop a frame instead of blocking the camera.

    def close(self):
        os.close(self.fd)


def decode(frame):
    if len(frame) < 4 or frame[0] > 3 or frame[1:3] != b'\xff\xd8':
        raise ValueError('Неверный кадр.')
    loader = GdkPixbuf.PixbufLoader.new_with_type('jpeg')
    invalid = []
    def bounds(target, w, h):
        if not (0 < w <= 1280 and 0 < h <= 960):
            invalid.append(True)
            target.set_size(1, 1)
    loader.connect('size-prepared', bounds)
    loader.write(bytes(frame[1:]))
    loader.close()
    pix = loader.get_pixbuf()
    if invalid or pix is None:
        raise ValueError('Неверный размер кадра.')
    if frame[0]:
        pix = pix.rotate_simple((360 - frame[0] * 90) % 360)
    w, h = pix.get_width(), pix.get_height()
    if (w, h) == (WIDTH, HEIGHT):
        return pix
    scale = min(WIDTH / w, HEIGHT / h)
    w, h = max(1, int(w * scale)), max(1, int(h * scale))
    pix = pix.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
    canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, WIDTH, HEIGHT)
    canvas.fill(0)
    pix.copy_area(0, 0, w, h, canvas, (WIDTH-w)//2, (HEIGHT-h)//2)
    return canvas


def stream(sock, enabled, display):
    sock.sendall(b'SVC1')
    with closing(direct.FileLink(sock)) as link:
        link.negotiate(shared_only=True)
        while enabled():
            n, = struct.unpack('!I', direct.read(sock, 4))
            if not 4 <= n <= direct.BLOCK:
                raise ValueError('Неверный размер видеопакета.')
            frame = decode(link.receive(n))
            if not enabled():
                return
            display(frame, 'Wi-Fi' if link.wifi else 'Bluetooth')
            sock.sendall(b'K')


class Panel:
    def __init__(self, app, page):
        self.app = app
        self.session = self.sock = self.peer = None
        self.phones = Gtk.ComboBoxText()
        self.outputs = Gtk.ComboBoxText()
        self.status = app.label()
        self.picture = Gtk.Image.new_from_icon_name('camera-video-symbolic', Gtk.IconSize.DIALOG)
        page.add(app.label('На телефоне откройте «Веб-камера» и начните трансляцию. Затем подключитесь здесь. Для плавного видео используйте общую сеть Wi-Fi.'))
        self.toggle = app.button('Подключить', self.start)
        self.refresh = app.button('Обновить', lambda _: self.reload())
        app.network_row(page, 'Доверенный телефон', self.phones, self.toggle)
        app.network_row(page, 'Выход для видеозвонков · 640 × 480 без звука', self.outputs, self.refresh)
        page.add(self.status)
        page.add(self.picture)
        self.help = app.label('Для видеозвонков установите модуль v4l2loopback для своего ядра, выполните команду ниже и нажмите «Обновить». Выберите выход перед подключением, затем выберите эту же камеру в приложении звонков.')
        page.add(self.help)
        command = app.label('sudo modprobe v4l2loopback exclusive_caps=1 card_label=Svyazka')
        command.set_selectable(True)
        page.add(command)
        self.reload()

    def reload(self):
        devices = trust.devices()
        if self.session and self.peer in devices:
            return
        self.stop()
        self.phones.remove_all()
        for address, item in devices.items():
            self.phones.append(address, item['name'] + ' · ' + address)
        self.phones.set_active(0)
        self.outputs.remove_all()
        self.outputs.append('preview', 'Только просмотр в «Связке»')
        for path in sorted(Path('/sys/devices/virtual/video4linux').glob('video[0-9]*')):
            try:
                self.outputs.append('/dev/' + path.name, path.name + ' · ' + (path / 'name').read_text().strip())
            except OSError:
                continue
        self.outputs.set_active(0)
        self.toggle.set_sensitive(bool(devices))
        self.status.set_text('Готово к подключению' if devices else 'Добавьте доверенный телефон во вкладке Android.')

    def stop(self):
        self.session = None
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock = None
        self.picture.set_from_icon_name('camera-video-symbolic', Gtk.IconSize.DIALOG)
        for item in (self.phones, self.outputs, self.refresh):
            item.set_sensitive(True)
        self.toggle.set_label('Подключить')
        self.status.set_text('Трансляция остановлена')

    def start(self, *_):
        if self.session:
            self.stop()
            return
        address = self.peer = self.phones.get_active_id()
        if address not in trust.devices():
            self.reload()
            return
        device = self.outputs.get_active_id()
        session = self.session = object()
        for item in (self.phones, self.outputs, self.refresh):
            item.set_sensitive(False)
        self.toggle.set_label('Остановить')
        self.status.set_text('Подключение…')
        pending = Event()

        def display(frame, transport):
            if self.session is session:
                self.picture.set_from_pixbuf(frame.scale_simple(400, 300, GdkPixbuf.InterpType.BILINEAR))
                self.status.set_text('Идёт трансляция · ' + transport +
                                     (' · просмотр' if device == 'preview' else ' · ' + device))
            pending.clear()

        def enabled():
            return self.session is session and address in trust.devices()

        def receive():
            port = wake.service_port(address, SERVICE)
            if not enabled():
                return
            with wake.secure_socket() as sock:
                self.sock = sock
                sock.connect((address, port))
                if not enabled():
                    return
                with (nullcontext() if device == 'preview' else closing(Output(device))) as output:
                    def frame(image, transport):
                        if output:
                            output.write(image)
                        if not pending.is_set():
                            pending.set()
                            GLib.idle_add(display, image, transport)
                    stream(sock, enabled, frame)

        def finish(_, error):
            if self.session is session:
                self.stop()
                if error:
                    self.status.set_text('Проверьте трансляцию на телефоне и выбранный выход. ' + error)
        self.app.background(receive, finish)
