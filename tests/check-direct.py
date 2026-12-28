"""Cross-language PLF5 loopback. Run with PYTHONPATH=src and JDK 17+."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import socket
import struct
import subprocess
import tempfile

import direct


@contextmanager
def peer(mode):
    with socket.socket() as server:
        server.bind(('127.0.0.1', 0))
        server.listen()
        server.settimeout(8)
        proc = subprocess.Popen(['java', '-cp', str(root), 'ru.altlinux.phonewake.FileHarness',
                                 mode, str(server.getsockname()[1]), str(phone)])
        try:
            with server.accept()[0] as link:
                link.settimeout(5)
                yield link
            assert proc.wait(timeout=8) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def header(name, size):
    return b'PLF5' + struct.pack('!HH', 1, len(name)) + name + struct.pack('!q', size)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    phone = root / 'phone'
    phone.mkdir()
    subprocess.run(['javac', '-encoding', 'UTF-8', '-d', tmp, 'android/src/FileProtocol.java',
                    'android/src/FileLink.java', 'android/src/Wire.java', 'tests/FileHarness.java'], check=True)
    data = bytes(range(256)) * 5000
    paths = [root / 'отчёт 1.bin', root / 'empty']
    paths[0].write_bytes(data)
    paths[1].touch()
    import phone_files
    import trust
    trust.CONFIG = root / 'config/app/trust.json'
    trust.DATA = root / 'data'
    mobile = '01:02:03:04:05:06'
    trust.save(mobile, 'Test')
    trust.set_sync(mobile, 'photos')
    (phone / 'photo.jpg').write_bytes(data)
    photo = phone_files.Item('a'*64, 'Camera/photo.jpg', len(data), 1000, True)
    transfers = []

    @contextmanager
    def library_channel(address, command, items):
        assert address == mobile and command == b'SVA1' and items == [photo]
        with peer('library') as link:
            yield link

    with patch('phone_files.channel', library_channel), patch('direct.on_link', return_value=True), patch('pathlib.Path.home', return_value=root):
        importer = phone_files.Importer(mobile)
        assert importer.sync([photo], lambda *args: transfers.append(args[-1])) == (1, False)
        assert transfers and all(transfers)
        assert importer.known(photo).read_bytes() == data
        assert importer.sync([photo]) == (0, False)
    (phone / 'photo.jpg').unlink()
    print('Java to Linux Wi-Fi-only import and duplicate suppression OK')
    with peer('reject') as link:
        try:
            direct.send(link, paths)
        except RuntimeError as error:
            assert 'отклонил' in str(error)
        else:
            raise AssertionError('Rejection ignored')
    assert not list(phone.iterdir())
    for bad in (header(b'../file', 1), header(b'x', direct.LIMIT + 1),
                header(b'x', 1) + b'R' + struct.pack('!I', 1) + b'z' + bytes(4) + bytes(32),
                header(b'x', 1) + b'R' + struct.pack('!I', 1)):
        left, right = socket.socketpair()
        with left, right:
            left.sendall(bad[:17] + b'B' + bad[17:] if bad.startswith(header(b'x', 1)) else bad)
            left.shutdown(socket.SHUT_WR)
            try:
                direct.receive(right, phone, lambda _: True)
            except (ValueError, ConnectionError):
                pass
            else:
                raise AssertionError('Invalid input accepted')
        with peer('invalid') as link:
            link.sendall(bad)
            link.shutdown(socket.SHUT_WR)
            if bad.startswith(header(b'x', 1)):
                assert link.recv(1) == b'A'
        assert not list(phone.glob('x'))
    events = []
    def record(*event):
        events.append(event)

    with patch.object(direct, 'on_link', return_value=True):
        with peer('break') as link:
            try:
                direct.send(link, paths, record)
            except OSError:
                pass
            else:
                raise AssertionError('Expected interrupted transfer')
        events.clear()
        with peer('receive') as link:
            assert direct.send(link, paths, record) == 2
        assert events[0][1] == direct.BLOCK and events[0][3]
        for path in paths:
            assert (phone / path.name).read_bytes() == path.read_bytes()
        paths[0].write_bytes(b'original')
        with peer('send-break') as link:
            def interrupt(name, done, size, fast):
                if done:
                    link.shutdown(socket.SHUT_RDWR)
                    raise ConnectionError()
            try:
                direct.receive(link, root, lambda _: True, interrupt)
            except ConnectionError:
                pass
        events.clear()
        with peer('send') as link:
            saved = direct.receive(link, root, lambda entries: entries == [('отчёт 1.bin', -1), ('empty', 0)], record)
        assert events[0][1] == direct.BLOCK and events[0][3]
        events.clear()
        from relay import Channel
        with peer('send') as link, patch.object(Channel, 'read_packet', side_effect=OSError()):
            retry = direct.receive(link, root, lambda _: True, record)
        assert events[0][3] and not events[1][3] and retry[0].read_bytes() == data
        events.clear()
        slow = root / 'slow'
        slow.write_bytes(b'original')
        with peer('slow') as link:
            direct.send(link, [slow], record)
        assert not events[0][3] and (phone / slow.name).read_bytes() == b'original'
        changed = root / 'changed'
        changed.write_bytes(data)
        with peer('break') as link:
            try:
                direct.send(link, [changed])
            except ConnectionError:
                pass
        changed.write_bytes(b'!' + data[1:])
        events.clear()
        with peer('receive') as link:
            direct.send(link, [changed], record)
        assert events[0][1] == 0 and (phone / changed.name).read_bytes() == changed.read_bytes()
        drop = root / 'drop'
        drop.write_bytes(data)
        events.clear()
        def lose_wifi(name, done, size, fast):
            record(name, done, size, fast)
            if done == direct.BLOCK:
                channel[0].sock.close()
        channel = []
        negotiate = direct.FileLink.negotiate
        def remember(self):
            negotiate(self)
            channel.append(self.wifi)
        with patch.object(direct.FileLink, 'negotiate', remember), peer('receive') as link:
            direct.send(link, [drop], lose_wifi)
        assert events[0][3] and not events[-1][3] and (phone / drop.name).read_bytes() == data
    assert [p.name for p in saved] == ['отчёт 1 (1).bin', 'empty (1)']
    assert [p.read_bytes() for p in saved] == [data, b'']
    assert paths[0].read_bytes() == b'original'
    # A rejected Wi-Fi route must never prevent a Bluetooth transfer.
    blocked = root / 'blocked'
    blocked.write_bytes(data)
    events.clear()
    with peer('receive') as link:
        direct.send(link, [blocked], record)
    assert not any(e[3] for e in events) and (phone / blocked.name).read_bytes() == data
    # Substitute only the physical AP, NIC and route. The two encrypted socket
    # endpoints, Bluetooth negotiation and cleanup run the production code.
    import relay
    original_parse = relay.parse_offer
    def parse_loopback(packet):
        assert packet[:4] == socket.inet_aton('127.0.0.1')
        return original_parse(socket.inet_aton('192.168.43.1') + packet[4:])

    @contextmanager
    def join(ssid, password, dead):
        assert ssid == b'PL-test' and password == 'temp-pass'
        state.append('joined')
        try:
            yield 'test0'
        finally:
            state.append('released')

    def connect(iface, ip, port):
        assert iface == 'test0' and ip == '192.168.43.1'
        if mode == 'hotspot-failed':
            raise OSError('DHCP failed')
        return socket.create_connection(('127.0.0.1', port), 2)

    for mode in ('hotspot', 'send-hotspot', 'hotspot-busy', 'hotspot-denied', 'hotspot-failed',
                 'hotspot-retry'):
        state = []
        events.clear()
        source = root / mode
        source.write_bytes(data)
        with patch.object(direct, 'idle_adapter', return_value=mode != 'hotspot-busy'), \
                patch.object(relay, 'parse_offer', parse_loopback), \
                patch.object(relay, 'local_wifi', join), patch.object(relay, 'wifi_socket', connect), \
                peer(mode) as link:
            if mode.startswith('send'):
                result = direct.receive(link, root, lambda _: True, record)[0]
            else:
                direct.send(link, [source], record)
                result = phone / mode
        assert result.read_bytes() == data
        assert state == ([] if mode in ('hotspot-denied', 'hotspot-busy', 'hotspot-retry') else ['joined', 'released'])
        assert events[0][3] == (mode in ('hotspot', 'send-hotspot'))
    import p2p
    original_endpoint = p2p.endpoint
    def endpoint(packet):
        return original_endpoint(socket.inet_aton('192.168.43.1') + packet[4:])

    class P2P:
        def start(self):
            return None if mode == 'p2p-busy' else '02:12:34:56:78:90'

        def select(self, name):
            assert name == 'Телефон'
            return mode != 'p2p-ambiguous'

        def activate(self):
            if mode == 'p2p-failed':
                raise OSError()
            return 'test0'

        def close(self):
            state.append('released')

    for mode in ('p2p', 'send-p2p', 'p2p-failed', 'p2p-busy', 'p2p-ambiguous'):
        state = []
        events.clear()
        source = root / mode
        source.write_bytes(data)
        with patch.object(p2p, 'Session', P2P), patch.object(p2p, 'endpoint', endpoint), \
                patch.object(direct, 'idle_adapter', return_value=False), \
                patch.object(relay, 'wifi_socket', connect), peer(mode) as link:
            if mode.startswith('send'):
                result = direct.receive(link, root, lambda _: True, record)[0]
            else:
                direct.send(link, [source], record)
                result = phone / mode
        assert result.read_bytes() == data and state == ['released']
        assert events[0][3] == ('direct' if mode in ('p2p', 'send-p2p') else False)
    tree = root / 'папка'
    nested = Path('папка/подпапка/файл.bin')
    (root / nested).parent.mkdir(parents=True)
    (root / nested).write_bytes(data)
    with patch.object(direct, 'on_link', return_value=True):
        with peer('receive') as link:
            assert direct.send(link, [tree]) == 1
        assert (phone / nested).read_bytes() == data
        with peer('send-tree') as link:
            directory = root / 'incoming'
            received = direct.receive(link, directory, lambda _: True)
        assert received[0] == directory / nested and received[0].read_bytes() == data
    print('PLF5 Java ↔ Python OK')
