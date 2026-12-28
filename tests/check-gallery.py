"""Private GTK test. Run with an isolated home, D-Bus session and Xvfb."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from phone_link import PhoneLink, GLib, Gtk
from gi.repository import Gdk
import phone_files
import trust

home = tempfile.TemporaryDirectory()
trust.DATA = Path(home.name) / 'data'
trust.CONFIG = Path(home.name) / 'config/app/trust.json'
peer = '01:02:03:04:05:06'
app = PhoneLink()
app.refresh_network = lambda: None
rows = [phone_files.Item('a'*64, 'Фото/Связка.png', 12784, 1000, True),
        phone_files.Item('b'*64, 'Документы/Текст.txt', 7, 2000, False)]
done = False


def start():
    trust.save(peer, 'Тестовый Android')
    app.gallery.reload()
    app.tabs.set_current_page(5)
    app.gallery.refresh()
    return False


def check():
    global done
    view = app.gallery
    if view.working or not view.rows:
        return True
    assert len(view.grid.get_children()) == 1
    view.kind.set_active_id('all')
    assert len(view.grid.get_children()) == 2
    view.grid.get_children()[0].get_child().set_active(True)
    assert view.save.get_sensitive()
    view.kind.set_active_id('photos')
    assert not view.selected
    GLib.timeout_add(450, finish)
    return False


def finish():
    if os.getenv('SVYZ_CAPTURE'):
        w = app.window.get_window()
        Gdk.pixbuf_get_from_window(w, 0, 0, w.get_width(), w.get_height()).savev(
            os.environ['SVYZ_CAPTURE'], 'png', [], [])
    view = app.gallery
    view.grid.get_children()[0].get_child().set_active(True)
    assert view.preview.get_sensitive()
    view.open_photo()
    GLib.timeout_add(200, check_photo)
    return False


def check_photo():
    global done
    if app.gallery.working:
        return True
    assert any(window.get_title() == 'Связка.png' for window in Gtk.Window.list_toplevels())
    done = True
    trust.save(peer)
    app.quit()
    return False


def original(peer, item, folder, progress):
    path = folder / 'Связка.png'
    path.write_bytes(Path('data/icons/svyazka.png').read_bytes())
    return path


def previews(peer, items):
    data = Path(os.environ['SVYZ_SAMPLE']).read_bytes() if os.getenv('SVYZ_SAMPLE') else b''
    return [data] * len(items)


with patch('phone_files.fetch', original), patch('phone_files.catalog', return_value=(rows, 0)), patch('phone_files.thumbnails', previews):
    GLib.timeout_add(400, start)
    GLib.timeout_add(700, check)
    GLib.timeout_add_seconds(8, app.quit)
    app.run([])
    assert done
    print('GTK gallery, photos, files and selection OK')
