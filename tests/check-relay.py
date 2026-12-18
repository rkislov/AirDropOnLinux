"""PYTHONPATH=src python3 tests/check-relay.py from the project root, with JDK on PATH."""
import concurrent.futures
import contextlib
import os
import socket
import socketserver
import struct
import subprocess
import tempfile
import time
from unittest.mock import patch

import relay


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        while data := self.request.recv(16384):
            self.request.sendall(data)


@contextlib.contextmanager
def harness(wifi=False):
    args = ['java', '-cp', classes, 'ru.altlinux.phonewake.RelayHarness', str(port)]
    with subprocess.Popen(args + (['wifi'] if wifi else []), stdout=subprocess.PIPE) as java:
        with socket.create_connection(('127.0.0.1', int(java.stdout.readline())), 5) as sock:
            try:
                yield sock
            finally:
                relay.close(sock)
                java.wait(timeout=5)


def roundtrip(size):
    client, proxy = socket.socketpair()
    with client:
        client.settimeout(8)
        session.slots.acquire()
        relay.spawn(session.handle, proxy)
        client.sendall(b'\x05\x01\x00')
        assert relay.read(client, 2) == b'\x05\x00'
        client.sendall(b'\x05\x01\x00\x03\x09echo.test' + struct.pack('!H', port))
        assert relay.read(client, 10)[:2] == b'\x05\x00'
        for _ in range(size):
            data = os.urandom(65536)
            client.sendall(data)
            assert relay.read(client, len(data)) == data


with tempfile.TemporaryDirectory() as classes, socketserver.ThreadingTCPServer(('127.0.0.1', 0), Echo) as echo:
    subprocess.run(['javac', '-d', classes, 'android/src/Relay.java', 'tests/RelayHarness.java'], check=True)
    port = echo.server_address[1]
    relay.spawn(echo.serve_forever)
    session = relay.Session('test', print)
    with harness() as bt:
        session.bt = relay.Channel(bt)
        relay.spawn(session.bt.listen)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(roundtrip, [8]*4))
        with harness(True) as fast:
            offer = bytes([192,168,10,1,1,1]) + bytes(32) + b'\x00\x04test\x00\x08password'
            with patch('relay.local_wifi', return_value=contextlib.nullcontext('wifi')), \
                    patch('relay.wifi_socket', return_value=fast):
                relay.spawn(session.upgrade, offer)
                for _ in range(100):
                    if session.fast:
                        break
                    time.sleep(.02)
                assert session.fast
                roundtrip(32)
                assert next(session.fast.ids) == 2
                session.fast.stop()
                for _ in range(100):
                    if not session.fast:
                        break
                    time.sleep(.02)
                assert not session.fast
                roundtrip(1)
        with harness(True) as fast:
            try:
                relay.Channel(fast, b'x'*32).receive()
                raise AssertionError('accepted wrong key')
            except ValueError:
                pass
        session.stop()
    echo.shutdown()
print('Bluetooth multiplex, encrypted Wi-Fi, fallback, bad key OK')
