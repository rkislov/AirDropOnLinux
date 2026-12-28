"""PLF5 file exchange over one authenticated RFCOMM connection per batch."""
import hashlib
import os
from pathlib import Path
import stat
import struct
import ipaddress
import json
import socket
import subprocess
import time
from contextlib import ExitStack, closing
from threading import Event
import unicodedata

ANDROID = 'fb1270be-9003-4814-abe1-b11d209570a1'
DESKTOP = 'fb1270be-9003-4814-abe1-b11d209570a2'
LIMIT = 8 * 1024**3
COUNT = 1024
CHUNK = 32768
BLOCK = 512 * 1024
FRAME = 16384


def read(sock, count):
    data = bytearray()
    while len(data) < count:
        block = sock.recv(count - len(data))
        if not block:
            raise ConnectionError('Передача прервана.')
        data.extend(block)
    return bytes(data)


def idle_adapter():
    try:
        from relay import idle_wifi
        return idle_wifi() is not None
    except Exception:
        # NetworkManager and the radio are optional for file transfers.
        return False


class FileLink:
    def __init__(self, sock):
        self.sock = sock
        self.is_direct = False
        self.wifi = None
        self.resources = ExitStack()

    def close(self):
        self.is_direct = False
        self.wifi = None
        self.resources.close()

    @property
    def transport(self):
        return 'direct' if self.is_direct else bool(self.wifi)

    def attach(self, tcp, key):
        from relay import Channel
        self.resources.callback(tcp.close)
        tcp.settimeout(7)
        tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.wifi = Channel(tcp, key)
        self.wifi.write_packet(b'PLF5!')

    def p2p(self):
        import p2p
        try:
            session = p2p.Session()
            self.resources.callback(session.close)
            mac = session.start()
        except Exception:
            mac = None
        if not mac:
            self.close()
            self.sock.sendall(b'N')
            return read(self.sock, 1)
        self.sock.sendall(b'Y' + mac.encode('ascii'))
        code = read(self.sock, 1)
        if code != b'P':
            self.close()
            return code
        raw = read(self.sock, read(self.sock, 1)[0])
        try:
            selected = session.select(raw.decode('utf-8'))
        except Exception:
            selected = False
        if not selected:
            self.close()
            self.sock.sendall(b'N')
            return read(self.sock, 1)
        self.sock.sendall(b'Y')
        try:
            iface = session.activate()
        except Exception:
            iface = None
        code = read(self.sock, 1)
        if code != b'H':
            self.close()
            return code
        length, = struct.unpack('!H', read(self.sock, 2))
        if length != 38:
            raise ValueError('Некорректный адрес Wi-Fi Direct.')
        offer = read(self.sock, length)
        try:
            from relay import wifi_socket
            address, port, key = p2p.endpoint(offer)
            if not iface:
                raise OSError()
            self.attach(wifi_socket(iface, address, port), key)
            self.is_direct = True
        except Exception:
            self.close()
        self.sock.sendall(b'C' if self.wifi else b'N')
        return read(self.sock, 1)

    def temporary(self):
        if not idle_adapter():
            self.sock.sendall(b'N')
            return read(self.sock, 1)
        self.sock.sendall(b'Y')
        code = read(self.sock, 1)
        if code != b'H':
            return code
        length, = struct.unpack('!H', read(self.sock, 2))
        if length > 137:
            raise ValueError('Некорректные параметры временной сети.')
        offer = read(self.sock, length)
        try:
            from relay import local_wifi, parse_offer, wifi_socket
            address, port, key, ssid, password = parse_offer(offer)
            if port < 1024 or not password.isprintable():
                raise ValueError()
            iface = self.resources.enter_context(local_wifi(ssid, password, Event()))
            self.attach(wifi_socket(iface, address, port), key)
        except Exception:
            # Includes libnm errors. Never expose the offer or password in diagnostics.
            self.close()
        self.sock.sendall(b'C' if self.wifi else b'N')
        return read(self.sock, 1)

    def negotiate(self, *, shared_only=False):
        code = read(self.sock, 1)
        if code == b'W':
            address = str(ipaddress.IPv4Address(read(self.sock, 4)))
            port, = struct.unpack('!H', read(self.sock, 2))
            key = read(self.sock, 32)
            try:
                if port >= 1024 and on_link(address):
                    self.attach(socket.create_connection((address, port), timeout=2), key)
            except (OSError, ValueError, subprocess.SubprocessError):
                self.close()
            code = read(self.sock, 1)
        if not shared_only and code == b'D':
            self.close()
            code = self.p2p()
        if not shared_only and code == b'T':
            self.close()
            code = self.temporary()
        if code == b'B':
            self.close()
        elif code != b'W' or not self.wifi:
            raise ConnectionError('Ошибка согласования Wi-Fi.')

    def send(self, data):
        self.sock.sendall(struct.pack('!I', len(data)))
        if self.wifi:
            try:
                for i in range(0, len(data), FRAME):
                    self.wifi.write_packet(data[i:i + FRAME])
            except OSError:
                pass  # The receiver decides whether to replay this block.
            reply = read(self.sock, 1)
            if reply == b'K':
                return
            if reply != b'F':
                raise ValueError('Ошибка подтверждения блока.')
            self.close()
        self.sock.sendall(data)

    def receive(self, n):
        if self.wifi:
            block = bytearray()
            try:
                while len(block) < n:
                    frame = self.wifi.read_packet()
                    if len(frame) != min(FRAME, n - len(block)):
                        raise ValueError()
                    block.extend(frame)
            except (OSError, ValueError):
                self.close()
                if getattr(self, 'wifi_only', False):
                    raise ConnectionError('Соединение Wi-Fi потеряно.')
                self.sock.sendall(b'F')
            else:
                self.sock.sendall(b'K')
                return block
        return read(self.sock, n)


def on_link(address):
    ip = ipaddress.ip_address(address)
    if ip.is_loopback or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return False
    result = subprocess.run(['/usr/sbin/ip', '-j', '-4', 'route', 'get', address], check=True,
                            timeout=1, capture_output=True)
    return any('gateway' not in row and row.get('dev') != 'lo' and row.get('type', 'unicast') == 'unicast'
               for row in json.loads(result.stdout))


def prefix(stream, length):
    digest = hashlib.sha256()
    while length:
        data = stream.read(min(BLOCK, length))
        if not data:
            raise IOError('Изменился размер файла.')
        length -= len(data)
        digest.update(data)
    return digest


def filename(name):
    if (not name.strip() or name in ('.', '..') or '/' in name or '\\' in name
            or len(name.encode('utf-8')) > 220
            or any(unicodedata.category(c) in ('Cc', 'Cf') for c in name)):
        raise ValueError('Недопустимое или слишком длинное имя файла.')
    return name


def relative(name):
    parts = name.split('/')
    if len(parts) > 24 or len(name.encode()) > 1024 or parts[0] == '.phone-link-resume':
        raise ValueError('Недопустимый путь.')
    for item in parts:
        filename(item)
    return name


def expand(paths):
    entries = []
    def visit(path, name):
        relative(name)
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            for child in sorted(path.iterdir()):
                visit(child, name + '/' + child.name)
        elif stat.S_ISREG(info.st_mode):
            entries.append((path, info, name))
            if len(entries) > COUNT:
                raise ValueError('Выберите не более 1024 файлов.')
        else:
            raise ValueError('Ссылки и специальные файлы не поддерживаются.')
    for path in map(Path, paths):
        visit(path, path.name)
    if not entries:
        raise ValueError('В выбранных папках нет файлов.')
    return entries


def offer(sock, paths):
    entries = expand(paths)
    header = bytearray(b'PLF5' + struct.pack('!H', len(entries)))
    total = 0
    for path, info, name in entries:
        raw = name.encode()
        total += info.st_size
        if total > LIMIT:
            raise ValueError('Общий размер превышает 8 ГиБ.')
        header.extend(struct.pack('!H', len(raw)) + raw + struct.pack('!q', info.st_size))
    sock.sendall(header)
    if read(sock, 1) != b'A':
        raise RuntimeError('Получатель отклонил передачу.')
    return entries


def send(sock, paths, progress=lambda *_: None):
    sock.settimeout(110)
    entries = offer(sock, paths)
    sock.settimeout(120)
    with closing(FileLink(sock)) as link:
        link.negotiate()
        for index, (path, info, name) in enumerate(entries, 1):
            title = f"{index}/{len(entries)} · {name}"
            with open(path, 'rb', opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as src:
                current = os.fstat(src.fileno())
                if not os.path.samestat(info, current) or current.st_size != info.st_size:
                    raise RuntimeError('Файл изменился после выбора.')
                sent, = struct.unpack('!Q', read(sock, 8))
                expected = read(sock, 32)
                digest = prefix(src, sent) if sent <= info.st_size else None
                if digest is None or digest.digest() != expected:
                    sent = 0
                    src.seek(0)
                    digest = hashlib.sha256()
                    sock.sendall(b'Z')
                else:
                    sock.sendall(b'R')
                progress(title, sent, info.st_size, link.transport)
                while sent < info.st_size:
                    data = src.read(min(BLOCK if link.wifi else CHUNK, info.st_size - sent))
                    if not data:
                        raise RuntimeError('Файл изменился во время передачи.')
                    link.send(data)
                    digest.update(data)
                    sent += len(data)
                    progress(title, sent, info.st_size, link.transport)
            sock.sendall(bytes(4) + digest.digest())
            if read(sock, 1) != b'K':
                raise RuntimeError('Получатель не подтвердил сохранение.')
    return len(entries)


def manifest(sock, magic=None):
    if (magic or read(sock, 4)) != b'PLF5':
        raise ValueError('Неизвестный формат передачи.')
    count, = struct.unpack('!H', read(sock, 2))
    if not 1 <= count <= COUNT:
        raise ValueError('Недопустимое число файлов.')
    entries = []
    total = 0
    for _ in range(count):
        length, = struct.unpack('!H', read(sock, 2))
        if not 1 <= length <= 1024:
            raise ValueError('Недопустимая длина имени.')
        name = relative(read(sock, length).decode('utf-8'))
        size, = struct.unpack('!q', read(sock, 8))
        total += max(0, size)
        if size < -1 or total > LIMIT:
            raise ValueError('Недопустимый размер передачи.')
        entries.append((name, size))
    return entries


def publish(temp, folder, name):
    parts = relative(name).split('/')
    base = Path(parts[-1])
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(folder, flags)
    try:
        for directory in parts[:-1]:
            try:
                os.mkdir(directory, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            child = os.open(directory, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        for i in range(10000):
            dest = base.name if not i else f'{base.stem} ({i}){base.suffix}'
            try:
                os.link(temp, dest, dst_dir_fd=fd)
                return folder.joinpath(*parts[:-1], dest)
            except FileExistsError:
                continue
        raise FileExistsError('Не удалось подобрать свободное имя.')
    finally:
        os.close(fd)


PNG_LIMIT = 4 * 1024 * 1024


def check_png(data):
    if not 33 <= len(data) <= PNG_LIMIT or data[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR':
        raise ValueError('Нужен PNG до 4 МиБ.')
    if not all(0 < edge <= 2048 for edge in struct.unpack('!II', data[16:24])):
        raise ValueError('Слишком большое изображение.')


def send_clip(address, text):
    from wake import service_port, secure_socket
    if isinstance(text, bytes):
        data = text
        check_png(data)
        header = b'PLCI' + struct.pack('!I', len(data))
    else:
        data = text.encode('utf-8')
        if not 0 < len(data) <= 65535 or '\x00' in text:
            raise ValueError('Передать можно только текст до 65535 байт.')
        header = b'PLCT' + struct.pack('!H', len(data))
    with secure_socket() as sock:
        sock.connect((address, service_port(address, ANDROID)))
        sock.settimeout(60)
        sock.sendall(header + data)
        if read(sock, 1) != b'K':
            raise RuntimeError('Разблокируйте телефон и разрешите этот тип обмена.')


def receive(sock, folder, confirm, progress=lambda *_: None, peer='local', clipboard=None, control=None, *, expected=None, wifi_only=False, store=None, handoff=None):
    sock.settimeout(20)
    magic = read(sock, 4)
    if expected is not None and magic != b'PLF5':
        raise ValueError('Ожидался файл из каталога телефона.')
    import companion
    if magic in (companion.PAIR, companion.NOTICE, companion.REMOVE):
        return companion.packet(sock, magic, peer, control)
    if magic == b'PLCI':
        length, = struct.unpack('!I', read(sock, 4))
        if not 33 <= length <= PNG_LIMIT:
            raise ValueError('Недопустимый размер PNG.')
        value = read(sock, length)
        check_png(value)
        ok = clipboard and clipboard(peer, value)
        sock.sendall(b'K' if ok else b'N')
        return None
    if magic in (b'PLCT', b'SVH1'):
        handler = clipboard if magic == b'PLCT' else handoff
        length, = struct.unpack('!H', read(sock, 2))
        value = read(sock, length).decode('utf-8')
        ok = bool(value and '\x00' not in value and handler and handler(peer, value))
        sock.sendall(b'K' if ok else b'N')
        return None
    entries = manifest(sock, magic)
    if expected is not None and entries != [expected]:
        raise ValueError('Файл на телефоне изменился. Обновите список.')
    if not confirm(entries):
        sock.sendall(b'N')
        return []
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    cache = folder / '.phone-link-resume'
    cache.mkdir(mode=0o700, exist_ok=True)
    info = cache.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('Проверьте права каталога докачки.')
    for item in cache.glob('*.part'):
        if item.lstat().st_mtime < time.time() - 7 * 86400:
            item.unlink(missing_ok=True)
    sock.settimeout(120)
    sock.sendall(b'A')
    saved = []
    total = 0
    with closing(FileLink(sock)) as link:
        link.negotiate()
        if wifi_only and not link.wifi:
            raise ConnectionError('Ожидание общей сети Wi-Fi.')
        link.wifi_only = wifi_only
        for index, (name, size) in enumerate(entries, 1):
            title = f"{index}/{len(entries)} · {name}"
            key = hashlib.sha256(f'{peer}:{size}:{name}'.encode()).hexdigest()
            part = cache / (key + '.part')
            # A crash between publishing the hard link and unlinking the cache
            # must never let a retry change an already published download.
            if part.exists() and part.lstat().st_nlink > 1:
                part.unlink()
            with open(part, 'a+b', opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW, 0o600)) as dest:
                done = dest.tell()
                if done > LIMIT - total or (size >= 0 and done > size):
                    dest.truncate(0)
                    done = 0
                dest.seek(0)
                digest = prefix(dest, done)
                sock.sendall(struct.pack('!Q', done) + digest.digest())
                resume = read(sock, 1)
                if resume == b'Z':
                    dest.seek(0)
                    dest.truncate()
                    digest = hashlib.sha256()
                    done = 0
                elif resume != b'R':
                    raise ValueError('Ошибка согласования докачки.')
                total += done
                progress(title, done, size, link.transport)
                while True:
                    n, = struct.unpack('!I', read(sock, 4))
                    if not n:
                        break
                    total += n
                    done += n
                    if n > BLOCK or total > LIMIT or (size >= 0 and done > size):
                        raise ValueError('Размер файла превышает заявленный.')
                    data = link.receive(n)
                    dest.write(data)
                    digest.update(data)
                    progress(title, done, size, link.transport)
                if (size >= 0 and done != size) or read(sock, 32) != digest.digest():
                    dest.truncate(0)
                    raise ValueError('Ошибка проверки размера или SHA-256.')
                dest.flush()
                os.fsync(dest.fileno())
                saved.append(store(part, name, digest.hexdigest()) if store else publish(part, folder, name))
            part.unlink()
            sock.sendall(b'K')
    return saved


def send_phone(address, paths, progress):
    from wake import secure_socket, service_port
    try:
        port = service_port(address, ANDROID)
    except (OSError, RuntimeError) as error:
        raise RuntimeError('Проверьте Bluetooth и выбор этого ПК в Phone Link 0.7.5 на Android.') from error
    with secure_socket() as sock:
        sock.connect((address, port))
        return send(sock, paths, progress)
