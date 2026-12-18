"""Cross-language PLF1 loopback. Run with PYTHONPATH=src and JDK 17+."""
from contextlib import contextmanager
from pathlib import Path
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
    return b'PLF1' + struct.pack('!HH', 1, len(name)) + name + struct.pack('!q', size)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    phone = root / 'phone'
    phone.mkdir()
    subprocess.run(['javac', '-encoding', 'UTF-8', '-d', tmp, 'android/src/FileProtocol.java',
                    'tests/FileHarness.java'], check=True)
    data = bytes(range(256)) * 1200
    paths = [root / 'отчёт 1.bin', root / 'empty']
    paths[0].write_bytes(data)
    paths[1].touch()
    with peer('reject') as link:
        try:
            direct.send(link, paths)
        except RuntimeError as error:
            assert 'отклонил' in str(error)
        else:
            raise AssertionError('Rejection ignored')
    assert not list(phone.iterdir())
    for bad in (header(b'../file', 1), header(b'x', direct.LIMIT + 1),
                header(b'x', 1) + b'\x00\x01z\x00\x00' + bytes(32),
                header(b'x', 1) + b'\x00\x01'):
        left, right = socket.socketpair()
        with left, right:
            left.sendall(bad)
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
        assert not list(phone.iterdir())
    with peer('receive') as link:
        assert direct.send(link, paths) == 2
    for path in paths:
        assert (phone / path.name).read_bytes() == path.read_bytes()
    paths[0].write_bytes(b'original')
    with peer('send') as link:
        saved = direct.receive(link, root, lambda entries: entries == [('отчёт 1.bin', -1), ('empty', 0)])
    assert [p.name for p in saved] == ['отчёт 1 (1).bin', 'empty (1)']
    assert [p.read_bytes() for p in saved] == [data, b'']
    assert paths[0].read_bytes() == b'original'
    print('PLF1 Java ↔ Python OK')
