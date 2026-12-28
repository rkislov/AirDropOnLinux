"""Read-only, phone-scoped catalog and incremental imports over authenticated RFCOMM."""
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import time

import direct
import trust
import wake


@dataclass(frozen=True)
class Item:
    key: str
    path: str
    size: int
    modified: int
    photo: bool


def identity(peer):
    if peer not in trust.devices():
        raise PermissionError('Добавьте телефон в доверенные устройства.')
    return peer.replace(':', '')


def private(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('Проверьте права личной папки «Связки».')
    return folder


def state(peer):
    return private(trust.DATA / 'alt-phone-link' / 'library' / identity(peer))


def destination(peer):
    return private(private(Path.home() / 'Связка') / identity(peer))


def mountpoint(peer):
    base = os.environ.get('XDG_RUNTIME_DIR') or '/run/user/' + str(os.getuid())
    return private(Path(base) / 'svyazka') / identity(peer)


def parse(data):
    try:
        rows = json.loads(data.decode('utf-8'))
    except (ValueError, RecursionError) as error:
        raise ValueError('Повреждён список файлов.') from error
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('Слишком много файлов. Выберите меньшую папку.')
    paths, keys, result = set(), set(), []
    for row in rows:
        if not isinstance(row, list) or len(row) != 5:
            raise ValueError('Неизвестный формат каталога.')
        key, path, size, modified, photo = row
        if not (isinstance(key, str) and re.fullmatch('[a-f0-9]{64}', key)
                and isinstance(path, str) and '/' in path and direct.relative(path) == path
                and type(size) is int and 0 <= size <= direct.LIMIT
                and type(modified) is int and 0 <= modified < 32503680000000
                and type(photo) is bool and path not in paths and key not in keys):
            raise ValueError('Повреждённая или повторная запись каталога.')
        paths.add(path)
        keys.add(key)
        result.append(Item(*row))
    return sorted(result, key=lambda x: (-x.modified, x.path))


@contextmanager
def channel(peer, command, items=()):
    with (state(peer) / 'channel.lock').open('a') as lock:
        deadline = time.monotonic() + 40
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise RuntimeError('Идёт передача. Повторите позже.')
                time.sleep(.15)
        identity(peer)
        port = wake.service_port(peer, direct.ANDROID)
        with wake.secure_socket() as sock:
            sock.connect((peer, port))
            sock.settimeout(65)
            query = command
            if items:
                query += bytes([len(items)]) + b''.join(item.key.encode('ascii') for item in items)
            sock.sendall(query)
            try:
                reply = direct.read(sock, 1)
            except OSError as error:
                raise RuntimeError('Проверьте Bluetooth и версию «Связки» на Android. Нужна 0.9.0.') from error
            if reply != b'K':
                raise RuntimeError({b'N': 'Откройте папку для этого ПК в «Связке» на Android.',
                                    b'R': 'Каталог изменился. Обновите список.',
                                    b'W': 'Ожидание общей сети Wi-Fi.',
                                    b'E': 'Проверьте доступ на Android или выберите меньшую папку.'}
                                   .get(reply, 'Обновите приложение на телефоне.'))
            yield sock


def sized(sock, limit):
    length, = struct.unpack('!I', direct.read(sock, 4))
    if length > limit:
        raise ValueError('Превышен размер данных каталога.')
    return direct.read(sock, length)


def catalog(peer):
    with channel(peer, b'SVL1') as sock:
        skipped, = struct.unpack('!I', direct.read(sock, 4))
        return parse(sized(sock, 4000000)), skipped


def thumbnails(peer, items):
    if not 1 <= len(items) <= 24:
        raise ValueError('Выберите до 24 миниатюр.')
    with channel(peer, b'SVT1', items) as sock:
        return [sized(sock, 131072) for _ in items]


def fetch(peer, item, folder, progress, *, auto=False, store=None):
    if shutil.disk_usage(folder).free < item.size + 32 * 1024**2:
        raise OSError('Недостаточно места на диске.')
    with channel(peer, b'SVA1' if auto else b'SVG1', [item]) as sock:
        return direct.receive(sock, folder, lambda _: True, progress, peer,
                              expected=(item.path, item.size), wifi_only=auto, store=store)[0]


def check(peer, item, auto):
    identity(peer)
    mode = trust.sync_mode(peer)
    if auto and not (mode == 'all' or mode == 'photos' and item.photo):
        raise PermissionError('Автокопирование отключено.')


def existing(root, relative):
    if not isinstance(relative, str):
        return None
    candidate = root
    for part in relative.split('/'):
        if part in ('', '.', '..'):
            return None
        candidate = candidate / part
        if candidate.is_symlink():
            return None
    return candidate if candidate.is_file() else None


def digest_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb', opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW)) as src:
        for chunk in iter(lambda: src.read(1048576), b''):
            digest.update(chunk)
    return digest.hexdigest()


_imports = Lock()


class Importer:
    def __init__(self, peer):
        self.peer = peer
        self.root = destination(peer)
        self.index = state(peer) / 'imports.json'
        self.reload()

    def reload(self):
        try:
            self.data = json.loads(self.index.read_text())
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    def known(self, item):
        row = self.data.get(item.key)
        if isinstance(row, dict):
            local = existing(self.root, row.get('file'))
            if local and local.stat().st_size == item.size and local.stat().st_mtime_ns == row.get('mtime'):
                return local
        return None

    def copy(self, item, auto=False, progress=lambda *_: None):
        with _imports:
            self.reload()
            return self._copy(item, auto, progress)

    def _copy(self, item, auto, progress):
        peer = self.peer
        check(peer, item, auto)
        old = self.known(item)
        if old:
            return old, False
        created = False

        def update(*args):
            check(peer, item, auto)
            progress(*args)

        def store(part, name, digest):
            nonlocal created
            check(peer, item, auto)
            matches = [name] + [v.get('file') for v in self.data.values()
                                if isinstance(v, dict) and v.get('sha') == digest]
            for relative in matches:
                path = existing(self.root, relative)
                if path and path.stat().st_size == item.size and digest_of(path) == digest:
                    break
            else:
                path = direct.publish(part, self.root, name)
                created = True
            self.data[item.key] = dict(file=str(path.relative_to(self.root)), sha=digest,
                                       mtime=path.stat().st_mtime_ns)
            trust.atomic(self.index, json.dumps(self.data, ensure_ascii=False), 0o600)
            return path

        return fetch(peer, item, self.root, update, auto=auto, store=store), created

    def sync(self, items, progress=lambda *_: None):
        mode = trust.sync_mode(self.peer)
        pending = [f for f in items if (mode == 'all' or mode == 'photos' and f.photo) and not self.known(f)]
        count = 0
        for item in pending[:25]:
            _, created = self.copy(item, auto=True, progress=progress)
            count += int(created)
        return count, len(pending) > 25
