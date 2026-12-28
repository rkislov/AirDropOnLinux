"""Per-user file/clipboard permissions. Bluetooth bonding is checked separately."""
import json
import os
from pathlib import Path
import re
import tempfile
import shlex

MAC = re.compile(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')
CONFIG = Path(os.getenv('XDG_CONFIG_HOME') or Path.home() / '.config') / 'alt-phone-link' / 'trust.json'
DATA = Path(os.getenv('XDG_DATA_HOME') or Path.home() / '.local/share')


def devices():
    try:
        values = json.loads(CONFIG.read_text())
        if isinstance(values, dict):
            return {k: v for k, v in values.items() if MAC.fullmatch(k) and isinstance(v, dict)
                    and isinstance(v.get('name'), str)}
    except (OSError, ValueError):
        pass
    return {}


def allowed(address, key):
    return devices().get(address, {}).get(key) is True


def atomic(path, content, mode):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as handle:
        handle.write(content)
    os.chmod(handle.name, mode)
    os.replace(handle.name, path)


def save(address, name=None, auto=False, clip=False, notify=False, ring=False, images=False):
    if not MAC.fullmatch(address):
        raise ValueError('Неверный адрес Bluetooth')
    peers = devices()
    item = DATA / 'kio/servicemenus' / ('phone-link-' + address.replace(':', '') + '.desktop')
    if name is None:
        peers.pop(address, None)
    else:
        name = ' '.join(name.split()).replace('\\', '').replace('%', '')[:48] or address
        sync = peers.get(address, {}).get('sync', 'off')
        peers[address] = dict(name=name, auto=auto, clip=clip, notify=notify, ring=ring, images=images, sync=sync)
    atomic(CONFIG, json.dumps(peers, ensure_ascii=False), 0o600)
    # Script entries also work on desktops without the Python menu loader.
    for manager in ('caja', 'nautilus'):
        scripts = (CONFIG.parent.parent if manager == 'caja' else DATA) / manager / 'scripts' / 'Phone Link'
        for old in scripts.glob('* ' + address.replace(':', '')):
            old.unlink(missing_ok=True)
        if name is not None:
            safe = re.sub(r'[^\w .-]', '_', name)
            script = scripts / (safe + ' ' + address.replace(':', ''))
            atomic(script, '#!/bin/sh\nexec /usr/bin/alt-phone-link --quick ' + shlex.quote(address)
                   + ' -- "$@"\n', 0o700)
    if name is None:
        item.unlink(missing_ok=True)
    else:
        atomic(item, f"""[Desktop Entry]
Type=Service
MimeType=application/octet-stream;inode/directory;
X-KDE-Protocol=file
X-KDE-Priority=TopLevel
Actions=QuickSend;

[Desktop Action QuickSend]
Name=Phone Link → {name} ({address[-5:]})
Icon=phone
Exec=/usr/bin/alt-phone-link --quick {address} -- %F
""", 0o700)


def sync_mode(address):
    return devices().get(address, {}).get("sync", "off")


def set_sync(address, mode):
    peers = devices()
    if address not in peers or mode not in ("off", "photos", "all"):
        raise ValueError("Сначала добавьте телефон в доверенные.")
    peers[address]["sync"] = mode
    atomic(CONFIG, json.dumps(peers, ensure_ascii=False), 0o600)
