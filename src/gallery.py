"""GTK gallery and background one-way sync. All Bluetooth and disk work runs off the GTK loop."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile

from gi.repository import Gio, GLib, Gtk, GdkPixbuf, Pango

import phone_files as files
import phone_mount
import trust


def thumbnail(data):
    if not data:
        return None
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type('jpeg')
        def scale(decoder, width, height):
            ratio = min(150 / max(width, 1), 112 / max(height, 1), 1)
            decoder.set_size(max(1, round(width * ratio)), max(1, round(height * ratio)))
        loader.connect('size-prepared', scale)
        loader.write(data)
        loader.close()
        image = loader.get_pixbuf()
        return image.apply_embedded_orientation() if image else None
    except GLib.Error:
        return None


class Sync:
    def __init__(self, app):
        self.app = app
        self.busy = False
        self.messages = {}
        self.due = {}
        self.view = None
        self.keep = False
        self.update()
        GLib.timeout_add_seconds(15, self.tick)

    def update(self):
        enabled = any(v.get('sync') in ('photos', 'all') for v in trust.devices().values())
        if enabled != self.keep:
            (self.app.hold if enabled else self.app.release)()
            self.keep = enabled

    def message(self, peer, text):
        self.messages[peer] = text
        if self.view and self.view.peer() == peer:
            self.view.status.set_text(text)

    def wake(self):
        self.due.clear()
        def resume():
            self.tick()
            return False
        GLib.timeout_add_seconds(5, resume)

    def tick(self):
        if self.busy or self.app.jobs or (self.view and self.view.working):
            return True
        now = time.monotonic()
        for address, settings in trust.devices().items():
            if settings.get('sync') in ('photos', 'all') and self.due.get(address, 0) <= now:
                self.start(address)
                break
        return True

    def start(self, peer):
        if self.busy:
            return
        self.busy = True
        self.message(peer, 'Автокопирование · проверяем каталог…')
        self.app.hold()

        def run():
            items, skipped = files.catalog(peer)
            count, more = files.Importer(peer).sync(items)
            return count, more, skipped

        def done(result, error):
            self.busy = False
            count, more, skipped = result or (0, False, 0)
            self.due[peer] = time.monotonic() + (10 if more else 180)
            if trust.sync_mode(peer) != 'off':
                text = 'Следующая попытка через 3 мин · ' + error if error else (
                    time.strftime('%H:%M') + f'  ·  Скопировано {count}  ·  Пропущено {skipped}')
                self.message(peer, text)
                if count:
                    self.app.notify_user('library-' + peer, 'Связка · Автокопирование',
                                         f'Новых файлов в папке «Связка» · {count}')
            self.app.release()

        self.app.background(run, done)


class Gallery:
    PAGE = 12

    def __init__(self, app, page):
        self.app, self.page = app, page
        self.sync = app.sync
        self.sync.view = self
        self.rows = []
        self.generation = self.index = 0
        self.changing = False
        self.selected = set()
        self.working = False
        self.device = Gtk.ComboBoxText()
        self.device.connect('changed', self.changed)
        head = Gtk.Box(spacing=8)
        head.pack_start(self.device, True, True, 0)
        head.add(app.button('Обновить', self.refresh))
        head.add(app.button('Доверие…', app.permissions))
        self.add(head)
        tools = Gtk.Box(spacing=8)
        self.kind = Gtk.ComboBoxText()
        self.kind.append('photos', 'Фото')
        self.kind.append('all', 'Все файлы')
        self.kind.set_active(0)
        self.kind.connect('changed', lambda *_: self.show(0))
        tools.pack_start(self.kind, True, True, 0)
        tools.add(app.button('Открыть в файловом менеджере', self.open_mount))
        tools.add(app.button('Отключить', self.disconnect))
        self.add(tools)
        settings = Gtk.Box(spacing=8)
        self.mode = Gtk.ComboBoxText()
        self.mode.append('off', 'Автокопирование выключено')
        self.mode.append('photos', 'По Wi-Fi · фотографии')
        self.mode.append('all', 'По Wi-Fi · все файлы')
        self.mode.connect('changed', self.mode_changed)
        settings.pack_start(self.mode, True, True, 0)
        settings.add(app.button('Копии на ПК', self.open_local))
        self.add(settings)
        self.status = app.label()
        self.add(self.status)
        nav = Gtk.Box(spacing=6)
        self.prev = app.button('←', lambda *_: self.show(self.index - 1))
        self.next = app.button('→', lambda *_: self.show(self.index + 1))
        self.summary = app.label()
        nav.add(self.prev)
        nav.pack_start(self.summary, True, True, 0)
        nav.add(self.next)
        self.preview = app.button('Просмотр', self.open_photo)
        nav.add(self.preview)
        self.save = app.button('Сохранить на ПК', self.download)
        nav.add(self.save)
        self.add(nav)
        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                min_children_per_line=1, homogeneous=True, column_spacing=6, row_spacing=6)
        self.add(self.grid)
        self.add(app.label('В «Связке» на Android выберите «Мои папки на ПК» → «Открыть папку для ПК». '
                           'Для галереи подойдёт DCIM. Оригиналы на телефоне остаются без изменений.'))
        self.reload()

    def add(self, widget):
        self.page.pack_start(widget, False, False, 0)

    def peer(self):
        return self.device.get_active_id()

    def alive(self):
        return self.sync.view is self

    def reload(self):
        previous = self.peer()
        self.changing = True
        self.device.remove_all()
        for peer, info in trust.devices().items():
            self.device.append(peer, info['name'] + ' · ' + peer)
        if not previous or not self.device.set_active_id(previous):
            self.device.set_active(0)
        self.changing = False
        self.changed()

    def changed(self, *_):
        if self.changing:
            return
        peer = self.peer()
        self.changing = True
        self.mode.set_active_id(trust.sync_mode(peer))
        self.mode.set_sensitive(bool(peer))
        self.changing = False
        self.rows = []
        self.show(0)
        self.status.set_text(self.sync.messages.get(peer) or (
            'Нажмите «Обновить», чтобы загрузить список файлов.' if peer
            else 'Сначала подключите телефон по QR-коду или добавьте его в доверенные.'))

    def mode_changed(self, *_):
        peer = self.peer()
        if self.changing or not peer:
            return
        mode = self.mode.get_active_id()
        if mode != 'off':
            dialog = Gtk.MessageDialog(transient_for=self.app.window, destroy_with_parent=True,
                modal=True, text='Включить автокопирование?')
            scope = 'Все файлы' if mode == 'all' else 'Все фотографии'
            dialog.format_secondary_text(scope + ' из открытых папок, включая существующие, будут скопированы '
                'в ~/Связка/' + files.identity(peer) + ' при общей сети Wi-Fi. Проверка каждые три минуты. '
                'Копии сохраняются после удаления оригиналов.')
            dialog.add_buttons('Отмена', Gtk.ResponseType.CANCEL, 'Включить', Gtk.ResponseType.OK)
            answer = dialog.run()
            dialog.destroy()
            if answer != Gtk.ResponseType.OK:
                self.changing = True
                self.mode.set_active_id(trust.sync_mode(peer))
                self.changing = False
                return
        try:
            trust.set_sync(peer, mode)
            self.sync.update()
            self.sync.due.pop(peer, None)
            self.sync.message(peer, 'Автокопирование выключено' if mode == 'off' else 'Ожидание синхронизации…')
            self.sync.tick()
        except (ValueError, OSError) as exc:
            self.status.set_text(str(exc))

    def refresh(self, *_):
        peer = self.peer()
        if not peer or self.working:
            return
        self.working = True
        self.rows = []
        self.show(0)
        self.status.set_text('Получаем список файлов по Bluetooth…')

        def loaded(result, error):
            self.working = False
            if not self.alive() or peer != self.peer():
                return
            self.rows, skipped = result or ([], 0)
            self.status.set_text(error or (f'Доступно файлов · {len(self.rows)}   Пропущено · {skipped}'
                if self.rows else 'В открытых папках нет доступных файлов.'))
            self.show(0)

        self.app.background(lambda: files.catalog(peer), loaded)

    def show(self, index):
        self.index = index
        self.generation += 1
        generation = self.generation
        self.selected.clear()
        self.preview.set_sensitive(False)
        self.save.set_sensitive(False)
        for child in self.grid.get_children():
            self.grid.remove(child)
        rows = [f for f in self.rows if f.photo or self.kind.get_active_id() == 'all']
        start = self.index * self.PAGE
        batch = rows[start:start + self.PAGE]
        self.prev.set_sensitive(index > 0)
        self.next.set_sensitive(start + self.PAGE < len(rows))
        self.summary.set_text(f'{start+1}–{start+len(batch)} из {len(rows)}' if rows else 'Нет файлов')
        images = {}

        def toggle(box, item):
            (self.selected.add if box.get_active() else self.selected.discard)(item)
            self.buttons()

        for item in batch:
            card = Gtk.ToggleButton()
            card.set_tooltip_text(item.path)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            image = Gtk.Image.new_from_icon_name('image-x-generic' if item.photo else 'text-x-generic',
                                                Gtk.IconSize.DIALOG)
            image.set_size_request(134, 105)
            if item.photo:
                images[item] = image
            box.add(image)
            name = Gtk.Label(label=Path(item.path).name, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=16)
            box.add(name)
            box.add(Gtk.Label(label=GLib.format_size(item.size)))
            card.add(box)
            card.connect('toggled', toggle, item)
            self.grid.add(card)
        self.grid.show_all()
        peer = self.peer()

        def loaded(result, error):
            if not self.alive() or generation != self.generation:
                return
            if error:
                self.status.set_text(error)
                return
            for image, data in zip(images.values(), result):
                pixbuf = thumbnail(data)
                if pixbuf:
                    image.set_from_pixbuf(pixbuf)

        if images:
            self.app.background(lambda: files.thumbnails(peer, list(images)), loaded)

    def buttons(self):
        self.save.set_sensitive(bool(self.selected) and not self.working)
        self.preview.set_sensitive(len(self.selected) == 1 and next(iter(self.selected)).photo and not self.working)

    def open_photo(self, *_):
        if self.working or len(self.selected) != 1:
            return
        peer, item = self.peer(), next(iter(self.selected))
        self.working = True
        self.buttons()
        self.status.set_text('Получаем оригинал…')
        self.app.hold()

        def run():
            with tempfile.TemporaryDirectory(dir=files.state(peer)) as tmp:
                path = files.fetch(peer, item, Path(tmp), lambda *_: files.identity(peer))
                fmt, width, height = GdkPixbuf.Pixbuf.get_file_info(str(path))
                if not fmt or fmt.get_name() not in ('jpeg', 'png', 'webp', 'heif', 'avif', 'gif') or width * height > 80000000:
                    raise ValueError('Просмотр недоступен. Сохраните файл на ПК.')
                return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 900, 600, True).apply_embedded_orientation()

        def loaded(pixbuf, error):
            self.working = False
            self.app.release()
            if not self.alive() or peer != self.peer():
                return
            self.buttons()
            self.status.set_text(error or item.path)
            if pixbuf:
                dialog = Gtk.Dialog(title=Path(item.path).name, transient_for=self.app.window,
                                    modal=True, destroy_with_parent=True)
                dialog.add_button('Закрыть', Gtk.ResponseType.CLOSE)
                dialog.get_content_area().add(Gtk.Image.new_from_pixbuf(pixbuf))
                dialog.connect('response', lambda *_: dialog.destroy())
                dialog.show_all()

        self.app.background(run, loaded)

    def download(self, *_):
        if self.working or not self.selected:
            return
        peer, chosen = self.peer(), list(self.selected)
        self.working = True
        self.app.hold()
        self.buttons()
        self.status.set_text('Сохраняем файлы…')

        def run():
            importer = files.Importer(peer)
            return sum(importer.copy(item)[1] for item in chosen)

        def done(count, error):
            self.working = False
            if self.alive():
                self.buttons()
            self.sync.message(peer, error or f'Новых файлов · {count}. См. «Копии на ПК».')
            self.app.release()

        self.app.background(run, done)

    def launch(self, path):
        try:
            Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
        except GLib.Error as exc:
            self.status.set_text(exc.message)

    def open_local(self, *_):
        if self.peer():
            try:
                self.launch(files.destination(self.peer()))
            except OSError as exc:
                self.status.set_text(str(exc))

    def open_mount(self, *_):
        peer = self.peer()
        if not peer or self.working:
            return
        self.status.set_text('Открываем телефон для чтения…')
        self.working = True
        self.buttons()
        self.app.hold()

        def start():
            if not Path('/dev/fuse').exists() or not shutil.which('fusermount3'):
                raise RuntimeError('Проверьте доступ к FUSE 3. Здесь можно сохранить файлы через «Все файлы».')
            point = files.mountpoint(peer)
            if os.path.ismount(point):
                return point, None
            proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name('phone_mount.py')),
                                     peer, str(os.getpid())], stdout=subprocess.DEVNULL)
            for _ in range(600):
                if proc.poll() is not None:
                    raise RuntimeError('Не удалось подключить папки. Проверьте FUSE 3 и доступ на телефоне.')
                if os.path.ismount(point):
                    return point, proc
                time.sleep(.2)
            proc.terminate()
            raise RuntimeError('Телефон не ответил вовремя.')

        def ready(result, error):
            self.working = False
            if self.alive():
                self.buttons()
            if result and result[1]:
                def completed():
                    if result[1].poll() is None:
                        return True
                    self.app.release()
                    return False
                GLib.timeout_add_seconds(2, completed)
            else:
                self.app.release()
            if self.alive() and peer == self.peer():
                if error:
                    self.status.set_text(error)
                else:
                    self.status.set_text('Папка подключена для чтения. Для завершения нажмите «Отключить».')
                    self.launch(result[0])

        self.app.background(start, ready)

    def disconnect(self, *_):
        peer = self.peer()
        if peer:
            self.app.background(lambda: phone_mount.unmount(files.mountpoint(peer)),
                                lambda _, err: self.sync.message(peer, err or 'Папка отключена'))
