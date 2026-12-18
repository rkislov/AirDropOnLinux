from pathlib import Path
import tempfile
import socket
import struct
import direct

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    tree = root / 'папка'
    sub = tree / 'данные'
    sub.mkdir(parents=True)
    file = sub / 'отчёт.txt'
    file.write_text('ok')
    assert direct.expand([tree])[0][2] == 'папка/данные/отчёт.txt'
    for name in ('../etc/passwd', 'a//file', '/file', 'a/../file', 'file\\x', '.phone-link-resume/x'):
        try:
            direct.relative(name)
        except ValueError:
            continue
        raise AssertionError(name)
    (tree / 'link').symlink_to(sub)
    try:
        direct.expand([tree])
        raise AssertionError('symlink followed')
    except ValueError:
        pass
    try:
        direct.publish(file, tree, 'link/x')
        raise AssertionError('symlink followed')
    except OSError:
        pass
    assert not (sub / 'x').exists()
    for ok in (False, True):
        client, server = socket.socketpair()
        with client, server:
            data = 'Привет'.encode()
            client.sendall(b'PLCT' + struct.pack('!H', len(data)) + data)
            assert direct.receive(server, root, None, clipboard=lambda peer, text: ok and text == 'Привет') is None
            assert client.recv(1) == (b'K' if ok else b'N')
    print('Paths and clipboard OK')
