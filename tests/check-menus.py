"""Run once per file manager, in separate processes to avoid loading two GTK versions."""
import importlib.util
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

name = sys.argv[1]
path = '/usr/share/' + name + '-python/extensions/phone_link_menu.py'
spec = importlib.util.spec_from_file_location('provider', path)
provider = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provider)
with tempfile.TemporaryDirectory() as tmp:
    t = provider.trust
    t.CONFIG = Path(tmp) / 'config/app/trust.json'
    t.DATA = Path(tmp) / 'data'
    address = '02:00:00:00:01:02'
    t.save(address, 'Тест')
    item = Mock()
    item.get_location.return_value.get_path.return_value = tmp
    item.get_file_type.return_value = provider.Gio.FileType.DIRECTORY
    args = (None, [item]) if name == 'caja' else ([item],)
    owner = provider.PhoneLinkMenu()
    quick, normal = owner.get_file_items(*args)
    with patch.object(provider.Gio.Subprocess, 'new') as spawn:
        quick.emit('activate')
        assert spawn.call_args.args[0][1:] == ['--quick', address, '--', tmp]
        normal.emit('activate')
        assert spawn.call_args.args[0][1:] == ['--', tmp]
    print(name, 'OK')
