"""Integration test. Run as an ordinary user in an isolated Linux session with FUSE 3."""
import os
from pathlib import Path
import tempfile
import time

with tempfile.TemporaryDirectory() as home:
    os.environ.update(HOME=home, XDG_RUNTIME_DIR=home, XDG_CONFIG_HOME=home, XDG_DATA_HOME=home)
    import phone_mount
    import phone_files as files
    import trust

    peer = '01:02:03:04:05:06'
    trust.save(peer, 'Android')
    item = files.Item('a'*64, 'Камера/Фото.jpg', 7, 1000, True)
    files.catalog = lambda peer: ([item], 0)

    def serve(peer, item, folder, progress):
        result = folder / 'test'
        result.write_bytes(b'picture')
        return result

    files.fetch = serve
    mount = files.mountpoint(peer)
    parent = os.getpid()
    pid = os.fork()
    if pid == 0:
        try:
            phone_mount.mount(peer, parent)
        finally:
            os._exit(0)
    try:
        for _ in range(120):
            if os.path.ismount(mount):
                break
            time.sleep(.05)
        assert os.path.ismount(mount)
        assert [p.name for p in mount.iterdir()] == ['Камера']
        path = mount / item.path
        assert path.stat().st_size == 7 and path.read_bytes() == b'picture'
        try:
            path.unlink()
            raise AssertionError('deletion permitted')
        except OSError:
            pass
        assert path.read_bytes() == b'picture'
        print('FUSE 3 directory, read and read-only protection OK')
    finally:
        phone_mount.unmount(mount)
        os.waitpid(pid, 0)
