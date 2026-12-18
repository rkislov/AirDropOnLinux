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
def harness():
    args = ['java', '-cp', classes, 'ru.altlinux.phonewake.RelayHarness', str(port)]
    with subprocess.Popen(args, stdout=subprocess.PIPE) as java:
        bt, wifi = map(int, java.stdout.readline().split())
        with socket.create_connection(('127.0.0.1', bt), 15) as sock:
            try:
                yield sock, wifi
            finally:
                relay.close(sock)
                java.wait(timeout=5)


def wait_for(predicate):
    for _ in range(400):
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError('handover timeout')


def upgrade(attempt):
    offer = bytes([192,168,10,1,1,1]) + bytes([attempt])*32 + b'\x00\x04test\x00\x08password'
    fast = socket.create_connection(('127.0.0.1', wifi), 5)
    with patch('relay.local_wifi', return_value=contextlib.nullcontext('wifi')), \
            patch('relay.wifi_socket', return_value=fast):
        relay.spawn(session.upgrade, offer)
        wait_for(lambda: session.bt.wifi is not None)
    return session.bt.wifi


def datagrams(steps=None):
    client, proxy = socket.socketpair()
    with client, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as echo_udp:
        echo_udp.bind(('127.0.0.1', port))
        for sock in (client, udp, echo_udp):
            sock.settimeout(4)
        channel = session.bt
        relay.spawn(channel.client, proxy, True)
        client.sendall(bytes([5, 1, 0]))
        assert relay.read(client, 2) == bytes([5, 0])
        client.sendall(bytes([5, 3, 0, 1]) + bytes(6))
        reply = relay.read(client, 10)
        assert reply[:8] == bytes([5, 0, 0, 1, 127, 0, 0, 1])
        target = ('127.0.0.1', int.from_bytes(reply[-2:], 'big'))
        header = bytes([0, 0, 0, 1, 127, 0, 0, 1]) + struct.pack('!H', port)
        original = None
        for size in (32, 1232, 4128, 77, 1232):
            if steps:
                next(steps)
            msg = os.urandom(size)
            udp.sendto(header + msg, target)
            received, sender = echo_udp.recvfrom(8192)
            if original is None:
                original = sender
            assert sender == original and received == msg
            echo_udp.sendto(msg, sender)
            assert udp.recv(8192) == header + msg


def roundtrip(size, steps=None):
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
            if steps:
                next(steps)
            data = os.urandom(65536)
            client.sendall(data)
            assert relay.read(client, len(data)) == data


def switches(first):
    yield
    for attempt in (first, first + 1):
        wire = upgrade(attempt)
        with patch.object(wire, 'write_packet', wraps=wire.write_packet) as writes:
            yield
            assert any(len(c.args[0]) > 21 for c in writes.call_args_list)
        wire.stop()
        wait_for(lambda: session.bt.wifi is None)
        yield


def interrupted_write():
    # Keep one TCP socket while dropping Wi-Fi during a full-duplex transfer.
    fast = upgrade(5)
    client, proxy = socket.socketpair()
    with client:
        client.settimeout(15)
        relay.spawn(session.bt.client, proxy)
        client.sendall(bytes([5,1,0]))
        assert relay.read(client, 2) == bytes([5,0])
        client.sendall(b'\x05\x01\x00\x03\x09echo.test' + struct.pack('!H', port))
        assert relay.read(client, 10)[:2] == bytes([5,0])
        data = os.urandom(8 * 1024 * 1024)
        relay.spawn(client.sendall, data)
        first = relay.read(client, 65536)
        fast.stop()
        assert first + relay.read(client, len(data)-len(first)) == data
        wait_for(lambda: session.bt.wifi is None)


with tempfile.TemporaryDirectory() as classes, socketserver.ThreadingTCPServer(('127.0.0.1', 0), Echo) as echo:
    subprocess.run(['javac', '-d', classes, 'android/src/Relay.java', 'android/src/Wire.java',
                    'android/src/Handover.java', 'tests/RelayHarness.java'], check=True)
    port = echo.server_address[1]
    relay.spawn(echo.serve_forever)
    session = relay.Session('test', print)
    with harness() as (bt, wifi):
        session.bt = relay.RoamingChannel(bt)
        relay.spawn(session.bt.listen)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(roundtrip, [8]*4))
        datagrams(switches(1))
        roundtrip(5, switches(3))
        interrupted_write()
        # Black-hole one Wi-Fi direction without closing the socket. Android's
        # read timeout should trigger replay on the still live Bluetooth path.
        def stall():
            yield
            wire = upgrade(6)
            with patch.object(wire, 'write_packet', return_value=None):
                yield
                assert session.bt.wifi is None
            yield

        roundtrip(3, stall())
        with socket.create_connection(('127.0.0.1', wifi), 5) as fast:
            try:
                session.bt.attach(relay.Channel(fast, b'x'*32))
                raise AssertionError('accepted wrong key')
            except ValueError:
                pass
        roundtrip(1)
        session.stop()
    echo.shutdown()
print('TCP multiplex, persistent UDP, in-flight Wi-Fi loss, bad key OK')
