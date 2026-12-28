"""Small control messages carried by the authenticated Bluetooth file profile."""
import hashlib
import io
import re
import secrets
import struct
import time

import direct
import trust

PAIR = b'SVQ1'
NOTICE = b'SVN1'
REMOVE = b'SVX1'


class Invitation:
    def __init__(self, adapter):
        if not trust.MAC.fullmatch(adapter):
            raise ValueError('Проверьте адрес адаптера Bluetooth')
        self.adapter = adapter
        self.token = secrets.token_hex(16)
        self.deadline = time.monotonic() + 120

    def valid(self, token):
        return bool(self.token and time.monotonic() < self.deadline
                    and secrets.compare_digest(self.token.encode(), token.encode()))

    def png(self):
        import segno
        data = io.BytesIO()
        segno.make_qr('SVZ1|' + self.adapter + '|' + self.token, error='m').save(
            data, kind='png', scale=6, border=4)
        return data.getvalue()


def ring(address, start):
    from wake import service_port, secure_socket
    if not trust.allowed(address, 'ring'):
        raise RuntimeError('Сохраните разрешение поиска для этого телефона.')
    with secure_socket() as link:
        link.connect((address, service_port(address, direct.ANDROID)))
        link.sendall(b'SVR1' if start else b'SVS1')
        if direct.read(link, 1) != b'K':
            raise RuntimeError('Проверьте разрешение поиска и доступность мелодии на телефоне.')
    return 'Сигнал запущен на 25 секунд' if start else 'Сигнал остановлен'


def packet(link, magic, peer, handler):
    length, = struct.unpack('!H', direct.read(link, 2))
    if not 1 <= length <= 2048:
        raise ValueError('Неверный размер команды')
    raw = direct.read(link, length).decode('utf-8')
    parts = raw.split('\0')
    valid = len(parts) == (3 if magic == NOTICE else 1) and re.fullmatch('[a-f0-9]{32}', parts[0])
    if magic != PAIR:
        valid = valid and trust.allowed(peer, 'notify')
    ok = bool(valid and handler and handler(peer, magic, parts))
    link.sendall(b'K' if ok else b'N')


def notice_key(peer, key):
    return 'android-' + hashlib.sha256((peer + key).encode()).hexdigest()[:32]
