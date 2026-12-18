"""Local SOCKS5 CONNECT server. The paired RFCOMM channel owns the session."""
import contextlib
import ipaddress
import itertools
import queue
import select
import socket
import struct
import threading

from wake import service_port, secure_socket

PORT = 10861


def spawn(action, *args):
    threading.Thread(target=action, args=args, daemon=True).start()


def read(sock, count):
    data = bytearray()
    while len(data) < count:
        block = sock.recv(count - len(data))
        if not block:
            raise ConnectionError("Канал закрыт")
        data.extend(block)
    return bytes(data)


def close(sock):
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)
    sock.close()


def destination(client):
    version, n = read(client, 2)
    if version != 5 or 0 not in read(client, n):
        client.sendall(b'\x05\xff')
        raise ValueError()
    client.sendall(b'\x05\x00')
    version, cmd, reserved = read(client, 3)
    if version != 5 or cmd not in (1, 3) or reserved:
        raise ValueError()
    kind = read(client, 1)[0]
    if kind == 3:
        host = read(client, read(client, 1)[0])
        if not 0 < len(host) <= 253 or not host.isascii() or b'\0' in host:
            raise ValueError()
    elif kind in (1, 4):
        host = str(ipaddress.ip_address(read(client, 4 if kind == 1 else 16))).encode()
    else:
        raise ValueError()
    port = read(client, 2)
    return port + host if cmd == 1 else None


class Channel:
    def __init__(self, sock, key=None):
        self.sock = sock
        self.cipher = None
        if key:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            self.cipher = AESGCM(key)
        self.tx = itertools.count()
        self.rx = itertools.count()
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        self.clients = {}
        self.dead = threading.Event()

    def send(self, op, ident=0, data=b''):
        with self.lock:
            packet = struct.pack('!cI', op, ident) + data
            if self.cipher:
                nonce = struct.pack('!IQ', 0, next(self.tx))
                packet = self.cipher.encrypt(nonce, packet, None)
            self.sock.sendall(struct.pack('!H', len(packet)) + packet)

    def receive(self):
        n, = struct.unpack('!H', read(self.sock, 2))
        if not 5 <= n <= 16405:
            raise ValueError()
        packet = read(self.sock, n)
        if self.cipher:
            from cryptography.exceptions import InvalidTag
            nonce = struct.pack('!IQ', 1, next(self.rx))
            try:
                packet = self.cipher.decrypt(nonce, packet, None)
            except InvalidTag as error:
                raise ValueError() from error
        if len(packet) < 5:
            raise ValueError()
        return (*struct.unpack('!cI', packet[:5]), packet[5:])

    def listen(self, offer=None):
        try:
            while not self.dead.is_set():
                op, ident, data = self.receive()
                if op == b'W' and offer:
                    spawn(offer, data)
                    offer = None
                elif op in (b'A', b'D', b'X'):
                    messages = self.clients.get(ident)
                    if messages is not None:
                        messages.put((op, data), timeout=5)
                elif op != b'P':
                    break
        except (OSError, ValueError, queue.Full):
            pass
        finally:
            self.stop()

    def stop(self):
        if not self.dead.is_set():
            self.dead.set()
            close(self.sock)
            for messages in list(self.clients.values()):
                with contextlib.suppress(queue.Full):
                    messages.put_nowait((b'X', b''))

    def forward(self, client, ident):
        try:
            while not self.dead.is_set():
                data = client.recv(16384)
                if not data:
                    break
                self.send(b'D', ident, data)
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                self.send(b'X', ident)

    def associate(self, control):
        # One SOCKS5 UDP association may carry several remote endpoints.
        flows = {}
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.bind(('127.0.0.1', 0))
            control.sendall(bytes([5, 0, 0, 1, 127, 0, 0, 1]) + struct.pack('!H', udp.getsockname()[1]))
            peer = None
            try:
                while not self.dead.is_set():
                    ready, _, _ = select.select([control, udp], [], [], 1)
                    if control in ready:
                        return
                    if not ready:
                        continue
                    data, sender = udp.recvfrom(16500)
                    if sender[0] != '127.0.0.1' or (peer and sender != peer):
                        continue
                    if len(data) < 4 or data[:3] != bytes(3) or data[3] not in (1, 4):
                        continue
                    offset = 8 if data[3] == 1 else 20
                    header, payload = data[:offset+2], data[offset+2:]
                    if not payload or len(payload) > 16384:
                        continue
                    peer = sender
                    ident = flows.get(header)
                    if ident not in self.clients:
                        if header not in flows and len(flows) >= 16:
                            continue
                        ident = next(self.ids)
                        flows[header] = ident
                        messages = queue.Queue(64)
                        self.clients[ident] = messages
                        host = str(ipaddress.ip_address(data[4:offset])).encode()
                        self.send(b'U', ident, header[-2:] + host)
                        spawn(self.replies, udp, peer, header, ident, messages)
                    self.send(b'D', ident, payload)
            finally:
                for ident in flows.values():
                    if self.clients.pop(ident, None) is not None:
                        with contextlib.suppress(OSError):
                            self.send(b'X', ident)

    def replies(self, udp, peer, header, ident, messages):
        try:
            while ident in self.clients and not self.dead.is_set():
                try:
                    op, data = messages.get(timeout=1)
                except queue.Empty:
                    continue
                if op == b'X':
                    return
                if op == b'D':
                    udp.sendto(header + data, peer)
        except OSError:
            pass
        finally:
            self.clients.pop(ident, None)

    def client(self, client, routed=False):
        ident = next(self.ids)
        messages = queue.Queue(64)
        self.clients[ident] = messages
        active = False
        try:
            client.settimeout(15)
            dest = destination(client)
            if dest is None:
                if not routed:
                    raise ValueError()
                active = True
                self.associate(client)
                return
            self.send(b'O', ident, dest)
            if messages.get(timeout=16)[0] != b'A':
                raise ConnectionError()
            client.sendall(b'\x05\x00\x00\x01' + bytes(6))
            active = True
            client.settimeout(180)
            spawn(self.forward, client, ident)
            while not self.dead.is_set():
                op, data = messages.get(timeout=185)
                if op != b'D':
                    break
                client.sendall(data)
        except (OSError, ValueError, queue.Empty):
            if not active:
                with contextlib.suppress(OSError):
                    client.sendall(b'\x05\x01\x00\x01' + bytes(6))
        finally:
            self.clients.pop(ident, None)
            close(client)
            if not active:
                with contextlib.suppress(OSError):
                    self.send(b'X', ident)


def parse_offer(data):
    ip = ipaddress.IPv4Address(data[:4])
    if not any(ip in ipaddress.ip_network(net) for net in
               ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError()
    port = int.from_bytes(data[4:6], 'big')
    key, data = data[6:38], data[38:]
    fields = []
    for _ in range(2):
        size = int.from_bytes(data[:2], 'big')
        if not size or len(data) < 2 + size:
            raise ValueError()
        fields.append(data[2:2+size])
        data = data[2+size:]
    ssid, password = fields
    if data or not port or len(ssid) > 32 or not 8 <= len(password) <= 63:
        raise ValueError()
    return str(ip), port, key, ssid, password.decode('ascii')


@contextlib.contextmanager
def local_wifi(ssid, password, dead):
    """Use only an idle Wi-Fi adapter and a volatile NetworkManager profile."""
    from gi.repository import Gio, GLib
    from network import network_manager, NM
    manager = network_manager()
    device = next((d for d in manager.get_devices()
                   if d.get_device_type() == NM.DeviceType.WIFI
                   and d.get_state() == NM.DeviceState.DISCONNECTED), None)
    if not device or dead.is_set():
        raise OSError()
    v = GLib.Variant
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    nm = 'org.freedesktop.NetworkManager'

    def call(method, args):
        return bus.call_sync(nm, '/org/freedesktop/NetworkManager', nm, method,
                             args, None, Gio.DBusCallFlags.NONE, 8000, None).unpack()

    profile = {
        'connection': {'id': v('s', 'Phone Link Wi-Fi'), 'type': v('s', '802-11-wireless'),
                       'autoconnect': v('b', False)},
        '802-11-wireless': {'ssid': v('ay', ssid), 'mode': v('s', 'infrastructure')},
        '802-11-wireless-security': {'key-mgmt': v('s', 'wpa-psk'), 'psk': v('s', password)},
        'ipv4': {'method': v('s', 'auto'), 'never-default': v('b', True),
                 'ignore-auto-dns': v('b', True), 'ignore-auto-routes': v('b', True)},
        'ipv6': {'method': v('s', 'disabled')}}
    options = {'persist': v('s', 'volatile'), 'bind-activation': v('s', 'dbus-client')}
    _, active, _ = call('AddAndActivateConnection2', v('(a{sa{sv}}ooa{sv})',
                         (profile, device.get_path(), '/', options)))
    try:
        for _ in range(44):
            if dead.wait(.5):
                break
            state = bus.call_sync(nm, active, 'org.freedesktop.DBus.Properties', 'Get',
                                  v('(ss)', (nm + '.Connection.Active', 'State')),
                                  None, Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
            if state == 2:
                yield device.get_iface()
                return
            if state > 2:
                break
        raise OSError()
    finally:
        with contextlib.suppress(GLib.Error):
            call('DeactivateConnection', v('(o)', (active,)))


def wifi_socket(iface, ip, port):
    sock = socket.socket()
    try:
        sock.settimeout(18)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode() + b'\0')
        sock.connect((ip, port))
        return sock
    except Exception:
        sock.close()
        raise


class Session:
    def __init__(self, address, notify, routed=False):
        self.routed = routed
        self.route = None
        self.address, self.notify = address, notify
        self.fast = None
        self.bt = None
        self.listener = None
        self.slots = threading.BoundedSemaphore(64)

    def start(self):
        try:
            port = service_port(self.address)
            sock = secure_socket()
            self.bt = Channel(sock)
            sock.connect((self.address, port))
            sock.settimeout(25)
            sock.sendall(b'INET2\n' if self.routed else b'INET1\n')
            try:
                reply = read(sock, 1)
            except OSError as error:
                if self.routed:
                    raise RuntimeError('Нет ответа. Проверьте Bluetooth и обновите APK до 0.6.2.') from error
                raise
            if reply not in ((b'4', b'6') if self.routed else (b'R',)):
                raise RuntimeError('Проверьте мобильную сеть и разрешение интернета в Phone Link на Android.')
            self.listener = socket.create_server(('127.0.0.1', 0 if self.routed else PORT))
            self.listener.settimeout(1)
            if self.routed:
                from routing import Route
                self.route = Route()
                self.route.start(self.listener.getsockname()[1], reply == b'6')
                spawn(self.route.watch, self.stop)
        except Exception:
            self.stop()
            raise
        spawn(self.bt.listen, self.upgrade)
        spawn(self.accept)
        spawn(self.ping, self.bt)

    def ping(self, channel):
        try:
            while not channel.dead.wait(6):
                channel.send(b'P')
        except OSError:
            channel.stop()

    def upgrade(self, data):
        try:
            ip, port, key, ssid, password = parse_offer(data)
            with local_wifi(ssid, password, self.bt.dead) as iface:
                with wifi_socket(iface, ip, port) as sock:
                    channel = Channel(sock, key)
                    if channel.receive() != (b'H', 0, b'') or self.bt.dead.is_set():
                        return
                    self.fast = channel
                    self.notify('Wi-Fi · новые соединения через телефон')
                    spawn(self.ping, channel)
                    channel.listen()
        except Exception:
            # Optional Wi-Fi may be denied by policy. Never log the offer or PSK.
            pass
        finally:
            self.fast = None
            if not self.bt.dead.is_set():
                self.notify('Bluetooth · ускорение Wi-Fi недоступно')

    def accept(self):
        try:
            while not self.bt.dead.is_set():
                try:
                    client, _ = self.listener.accept()
                except socket.timeout:
                    continue
                if self.slots.acquire(False):
                    spawn(self.handle, client)
                else:
                    client.close()
        except OSError:
            pass
        finally:
            self.stop()
            self.notify(None)

    def handle(self, client):
        try:
            channel = self.fast
            (channel if channel and not channel.dead.is_set() else self.bt).client(client, self.routed)
        finally:
            self.slots.release()

    def stop(self):
        if self.route:
            self.route.stop()
        if self.bt:
            self.bt.stop()
        if self.fast:
            self.fast.stop()
        if self.listener:
            self.listener.close()
