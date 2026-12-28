"""Loopback for the Android control channel. PYTHONPATH=src python3 tests/check-companion.py"""
from pathlib import Path
import socket
import struct
import tempfile
from unittest.mock import patch

import companion
import direct
import trust

peer = '02:00:00:00:01:02'
other = '02:00:00:00:01:03'
invite = companion.Invitation(peer)
assert invite.png().startswith(b'\x89PNG')
assert invite.valid(invite.token) and not invite.valid('f' * 33)
with patch('time.monotonic', return_value=invite.deadline):
    assert not invite.valid(invite.token)

events = []


def accept(address, magic, fields):
    if magic == companion.PAIR:
        if not invite.valid(fields[0]):
            return False
        invite.token = None
    events.append((address, magic, fields))
    return True


def send(magic, content, address=peer):
    data = content.encode()
    client, server = socket.socketpair()
    with client, server:
        client.settimeout(1)
        client.sendall(magic + struct.pack('!H', len(data)) + data)
        assert direct.receive(server, None, None, peer=address, control=accept) is None
        return client.recv(1)


with tempfile.TemporaryDirectory() as tmp:
    trust.CONFIG = Path(tmp) / 'config/app/trust.json'
    trust.DATA = Path(tmp) / 'data'
    token = invite.token
    assert send(companion.PAIR, 'a' * 31) == b'N'
    assert send(companion.PAIR, token) == b'K'
    assert send(companion.PAIR, token) == b'N'
    trust.save(peer, 'Android')
    message = token + '\0Почта\0Привет'
    assert send(companion.NOTICE, message) == b'N'
    trust.save(peer, 'Android', notify=True, ring=True)
    assert send(companion.NOTICE, message, other) == b'N'
    assert send(companion.NOTICE, message + '\0more') == b'N'
    assert send(companion.NOTICE, message) == b'K'
    assert events[-1][2] == [token, 'Почта', 'Привет']
    assert send(companion.REMOVE, token) == b'K'
    assert companion.notice_key(peer, token) != companion.notice_key(other, token)
    try:
        send(companion.NOTICE, 'x' * 2049)
        raise AssertionError('oversize message accepted')
    except ValueError:
        pass
    with patch('wake.secure_socket') as sock, patch('wake.service_port', return_value=7):
        link = sock.return_value.__enter__.return_value
        link.recv.return_value = b'K'
        for start, command in [(True, b'SVR1'), (False, b'SVS1')]:
            companion.ring(peer, start)
            link.sendall.assert_called_with(command)
        trust.save(peer)
        assert send(companion.NOTICE, message) == b'N'
        try:
            companion.ring(peer, True)
            raise AssertionError('revoked peer rang phone')
        except RuntimeError:
            pass
print('QR expiry & replay, notifications, removal, ring and revocation OK')
