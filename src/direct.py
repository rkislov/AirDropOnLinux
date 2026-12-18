"""PLF1 file exchange over one authenticated RFCOMM connection per batch."""
import hashlib
import os
from pathlib import Path
import stat
import struct
import tempfile
import unicodedata

ANDROID = 'fb1270be-9003-4814-abe1-b11d209570a1'
DESKTOP = 'fb1270be-9003-4814-abe1-b11d209570a2'
LIMIT = 8 * 1024**3
COUNT = 64
CHUNK = 32768


def read(sock, count):
    data = bytearray()
    while len(data) < count:
        block = sock.recv(count - len(data))
        if not block:
            raise ConnectionError('Передача прервана.')
        data.extend(block)
    return bytes(data)


def filename(name):
    if (not name.strip() or name in ('.', '..') or '/' in name or '\\' in name
            or len(name.encode('utf-8')) > 220
            or any(unicodedata.category(c) in ('Cc', 'Cf') for c in name)):
        raise ValueError('Недопустимое или слишком длинное имя файла.')
    return name


def offer(sock, paths):
    if not 1 <= len(paths) <= COUNT:
        raise ValueError('Выберите от 1 до 64 файлов.')
    header = bytearray(b'PLF1' + struct.pack('!H', len(paths)))
    entries = []
    total = 0
    for path in map(Path, paths):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Выберите обычные файлы без символических ссылок.')
        raw = filename(path.name).encode()
        total += info.st_size
        if total > LIMIT:
            raise ValueError('Общий размер превышает 8 ГиБ.')
        header.extend(struct.pack('!H', len(raw)) + raw + struct.pack('!q', info.st_size))
        entries.append((path, info))
    sock.sendall(header)
    if read(sock, 1) != b'A':
        raise RuntimeError('Получатель отклонил передачу.')
    return entries


def send(sock, paths, progress=lambda *_: None):
    sock.settimeout(110)
    entries = offer(sock, paths)
    sock.settimeout(60)
    for path, info in entries:
        digest = hashlib.sha256()
        sent = 0
        with open(path, 'rb', opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as src:
            current = os.fstat(src.fileno())
            if not os.path.samestat(info, current) or current.st_size != info.st_size:
                raise RuntimeError('Файл изменился после выбора.')
            while sent < info.st_size:
                data = src.read(min(CHUNK, info.st_size - sent))
                if not data:
                    raise RuntimeError('Файл изменился во время передачи.')
                sock.sendall(struct.pack('!H', len(data)) + data)
                digest.update(data)
                sent += len(data)
                progress(path.name, sent, info.st_size)
        sock.sendall(bytes(2) + digest.digest())
        if read(sock, 1) != b'K':
            raise RuntimeError('Получатель не подтвердил сохранение.')
    return len(entries)


def manifest(sock):
    if read(sock, 4) != b'PLF1':
        raise ValueError('Неизвестный формат передачи.')
    count, = struct.unpack('!H', read(sock, 2))
    if not 1 <= count <= COUNT:
        raise ValueError('Недопустимое число файлов.')
    entries = []
    total = 0
    for _ in range(count):
        length, = struct.unpack('!H', read(sock, 2))
        if not 1 <= length <= 220:
            raise ValueError('Недопустимая длина имени.')
        name = filename(read(sock, length).decode('utf-8'))
        size, = struct.unpack('!q', read(sock, 8))
        total += max(0, size)
        if size < -1 or total > LIMIT:
            raise ValueError('Недопустимый размер передачи.')
        entries.append((name, size))
    return entries


def publish(temp, folder, name):
    base = Path(name)
    for i in range(10000):
        dest = folder / (name if not i else f'{base.stem} ({i}){base.suffix}')
        try:
            os.link(temp, dest)
            return dest
        except FileExistsError:
            continue
    raise FileExistsError('Не удалось подобрать свободное имя.')


def receive(sock, folder, confirm, progress=lambda *_: None):
    sock.settimeout(20)
    entries = manifest(sock)
    if not confirm(entries):
        sock.sendall(b'N')
        return []
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    sock.settimeout(60)
    sock.sendall(b'A')
    saved = []
    total = 0
    for name, size in entries:
        digest = hashlib.sha256()
        done = 0
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.phone-link-') as dest:
            while True:
                n, = struct.unpack('!H', read(sock, 2))
                if not n:
                    break
                total += n
                done += n
                if n > CHUNK or total > LIMIT or (size >= 0 and done > size):
                    raise ValueError('Размер файла превышает заявленный.')
                data = read(sock, n)
                dest.write(data)
                digest.update(data)
                progress(name, done, size)
            if (size >= 0 and done != size) or read(sock, 32) != digest.digest():
                raise ValueError('Ошибка проверки размера или SHA-256.')
            dest.flush()
            os.fsync(dest.fileno())
            saved.append(publish(dest.name, folder, name))
        sock.sendall(b'K')
    return saved


def send_phone(address, paths, progress):
    from wake import secure_socket, service_port
    try:
        port = service_port(address, ANDROID)
    except (OSError, RuntimeError) as error:
        raise RuntimeError('Проверьте Bluetooth и выбор этого ПК в Phone Link 0.7.0 на Android.') from error
    with secure_socket() as sock:
        sock.connect((address, port))
        return send(sock, paths, progress)
