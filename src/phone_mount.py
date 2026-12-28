"""Private FUSE3 mount. Only registry entries issued by the selected Android peer are readable."""
import errno
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
from threading import Thread

import phone_files as files
import trust


class Tree:
    def __init__(self, peer):
        self.peer = peer
        self.handles = {}
        self.serial = 0
        self.loaded = None
        self.refresh()

    def refresh(self):
        if self.peer not in trust.devices():
            raise OSError(errno.EACCES, 'Доверие отозвано')
        if self.loaded is not None and time.monotonic() - self.loaded < 45:
            return
        try:
            rows, _ = files.catalog(self.peer)
        except (ValueError, RuntimeError, OSError) as exc:
            self.paths, self.dirs = {}, {'/': set()}
            raise OSError(errno.EIO, str(exc)) from exc
        paths, dirs = {}, {'/': set()}
        for entry in rows:
            node = '/'
            parts = entry.path.split('/')
            for i, part in enumerate(parts):
                dirs[node].add(part)
                node = node.rstrip('/') + '/' + part
                if i < len(parts) - 1:
                    dirs.setdefault(node, set())
                else:
                    paths[node] = entry
        if dirs.keys() & paths.keys():
            raise OSError(errno.EIO, 'Некорректный каталог')
        self.paths, self.dirs = paths, dirs
        self.loaded = time.monotonic()

    def getattr(self, path, fh=None):
        self.refresh()
        attrs = dict(st_uid=os.getuid(), st_gid=os.getgid())
        if path in self.dirs:
            return dict(attrs, st_mode=stat.S_IFDIR | 0o500, st_nlink=2)
        item = self.paths.get(path)
        if item is None:
            raise OSError(errno.ENOENT, path)
        stamp = item.modified / 1000
        return dict(attrs, st_mode=stat.S_IFREG | 0o400, st_size=item.size, st_nlink=1,
                    st_mtime=stamp, st_ctime=stamp, st_atime=stamp)

    def readdir(self, path, fh):
        self.refresh()
        if path not in self.dirs:
            raise OSError(errno.ENOENT, path)
        return ['.', '..'] + sorted(self.dirs[path])

    def open(self, path, flags):
        if flags & (os.O_ACCMODE | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise OSError(errno.EROFS, path)
        self.refresh()
        if path not in self.paths:
            raise OSError(errno.ENOENT, path)
        self.serial += 1
        self.handles[self.serial] = (self.paths[path], None)
        return self.serial

    def read(self, path, size, offset, fh):
        if self.peer not in trust.devices():
            raise OSError(errno.EACCES, path)
        item, stream = self.handles[fh]
        if stream is None:
            try:
                # A verified transfer is opened once, unlinked immediately, and closed on release.
                with tempfile.TemporaryDirectory(dir=files.state(self.peer)) as tmp:
                    original = files.fetch(self.peer, item, Path(tmp),
                                           lambda *_: files.identity(self.peer))
                    stream = original.open('rb')
                self.handles[fh] = item, stream
            except (OSError, ValueError, RuntimeError) as exc:
                self.loaded = None
                raise OSError(errno.EIO, str(exc)) from exc
        return os.pread(stream.fileno(), size, offset)

    def release(self, path, fh):
        _, stream = self.handles.pop(fh)
        if stream:
            stream.close()
        return 0


def unmount(path):
    if os.path.ismount(path):
        subprocess.run(['fusermount3', '-u', '-z', str(path)], check=True, timeout=8)


def mount(peer, parent):
    os.environ['FUSE_LIBRARY_NAME'] = 'fuse3'
    from mfusepy import FUSE, Operations

    class Phone(Tree, Operations):
        pass

    point = files.private(files.mountpoint(peer))
    if os.path.ismount(point) or any(point.iterdir()):
        raise RuntimeError('Каталог занят.')
    tree = Phone(peer)

    def watch():
        while os.getppid() == parent and peer in trust.devices():
            time.sleep(2)
        unmount(point)

    Thread(target=watch, daemon=True).start()
    FUSE(tree, str(point), foreground=True, nothreads=True, ro=True, nodev=True, nosuid=True,
         noexec=True, default_permissions=True, fsname='Svyazka-' + files.identity(peer))


if __name__ == '__main__':
    mount(sys.argv[1], int(sys.argv[2]))
