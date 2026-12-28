"""PYTHONPATH=src python3 tests/check-library.py, no real phone, user data or mount needed."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
from unittest.mock import patch

import direct
import phone_files as files
import phone_mount
import trust

peer = '01:02:03:04:05:06'
rows = [['a' * 64, 'Камера/фото.png', 5, 1200, True],
        ['b' * 64, 'Файлы/тест.txt', 5, 1100, False]]


def encoded(values):
    return json.dumps(values, ensure_ascii=False).encode()


def packet(data):
    return struct.pack('!I', len(data)) + data


def payload(name, body):
    name = name.encode()
    return (b'PLF5' + struct.pack('!HH', 1, len(name)) + name + struct.pack('!q', len(body)) +
            b'BR' + packet(body) + packet(b'') + hashlib.sha256(body).digest())


def rejected(action):
    try:
        action()
    except (OSError, RuntimeError, ValueError):
        return
    raise AssertionError('unsafe operation accepted')


for row in [rows * 2, ['bad'], [[1, 'a/b', 1, 1, True]], [['a' * 64, 'a/../b', 1, 1, True]],
            [['a' * 64, '/tmp/out', 1, 1, True]], [['a' * 64, 'a/b', -1, 123, True]],
            [['a' * 64, 'a/b', 1, 0, 'yes']]]:
    rejected(lambda: files.parse(encoded(row)))

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
    trust.CONFIG = Path(tmp) / 'config/app/trust.json'
    trust.DATA = Path(tmp) / 'data'
    rejected(lambda: files.identity(peer))
    trust.save(peer, 'Android')
    assert trust.sync_mode(peer) == 'off'
    trust.set_sync(peer, 'photos')
    trust.save(peer, 'Android', clip=True)
    assert trust.sync_mode(peer) == 'photos'
    photo, text = files.parse(encoded(rows))

    @contextmanager
    def channel(address, command, items=()):
        assert peer == address
        client, server = socket.socketpair()
        with client, server:
            if command == b'SVL1':
                client.sendall(struct.pack('!I', 0) + packet(encoded(rows)))
            elif command == b'SVT1':
                client.sendall(packet(b'preview'))
            else:
                client.sendall(payload(items[0].path, b'hello'))
            client.shutdown(socket.SHUT_WR)
            yield server

    with patch.object(files, 'channel', channel):
        assert files.catalog(peer) == ([photo, text], 0)
        assert files.thumbnails(peer, [photo]) == [b'preview']
        importer = files.Importer(peer)
        rejected(lambda: importer.copy(text, auto=True))
        rejected(lambda: importer.copy(photo, auto=True))  # Bluetooth-only transport
        assert not importer.known(photo)
        local, fresh = importer.copy(photo)
        assert fresh and local.read_bytes() == b'hello'
        assert files.Importer(peer).copy(photo) == (local, False)
        duplicate = files.Item('c' * 64, 'Камера/копия.png', 5, 1201, True)
        assert importer.copy(duplicate) == (local, False)
        local.write_bytes(b'changed')
        new, fresh = importer.copy(photo)
        assert fresh and new != local and local.read_bytes() == b'changed'
        assert importer.sync([photo, text]) == (0, False)
        tree = phone_mount.Tree(peer)
        assert 'Камера' in tree.readdir('/', 0)
        assert tree.getattr('/' + photo.path)['st_size'] == 5
        rejected(lambda: tree.open('/' + text.path, os.O_WRONLY))
        rejected(lambda: tree.open('/../private', os.O_RDONLY))
        handle = tree.open('/' + text.path, os.O_RDONLY)
        assert tree.read(None, 3, 1, handle) == b'ell'
        trust.save(peer)
        rejected(lambda: tree.read(None, 2, 0, handle))
        tree.release(None, handle)
        assert new.exists() and local.exists()
        assert trust.sync_mode(peer) == 'off'

    left, right = socket.socketpair()
    with left, right:
        left.sendall(payload('other/file', b'hello'))
        rejected(lambda: direct.receive(right, tmp, lambda _: True, expected=(photo.path, 5)))
        assert not (Path(tmp) / 'other').exists()

print('Catalog, Wi-Fi-only auto mode, duplicate handling, read-only access and revocation OK')
