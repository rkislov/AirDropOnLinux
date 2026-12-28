"""Desktop controls for trust, foreground clipboard sharing and file notifications."""
import hashlib
from pathlib import Path
from urllib.parse import urlsplit
from threading import Event
import time
from gi.repository import Gio, GLib, Gtk, Gdk, GdkPixbuf
import direct
import companion
import tether
import trust


def web_link(text):
    if not text.isascii() or any(ord(c) < 33 or ord(c) == 127 or c == '\\' for c in text):
        return False
    try:
        parts = urlsplit(text)
        return bool(parts.scheme in ('https', 'http') and parts.hostname and parts.username is None
                    and '%' not in parts.netloc and parts.port != 0)
    except ValueError:
        return False


def png_bytes(image):
    width, height = image.get_width(), image.get_height()
    if max(width, height) > 2048:
        scale = 2048 / max(width, height)
        image = image.scale_simple(max(1, int(width * scale)), max(1, int(height * scale)),
                                   GdkPixbuf.InterpType.BILINEAR)
    ok, raw = image.save_to_bufferv('png', [], [])
    if not ok:
        raise ValueError('Не удалось создать PNG.')
    direct.check_png(raw)
    return bytes(raw)


class Job:
    def __init__(self, app, direction):
        self.app, self.key = app, direction
        self.cancelled = Event()
        self.paused = Event()
        self.last = 0
        self.message = 'Подключение…'
        app.jobs[direction] = self
        app.hold()
        if direction == "out":
            self.display(self.message)

    def display(self, message):
        if self.app.jobs.get(self.key) is not self:
            return
        self.app.show_file_status(message)
        self.message = message
        if time.monotonic() - self.last < 1:
            return
        self.last = time.monotonic()
        title = 'Отправка' if self.key == 'out' else 'Приём'
        notice = Gio.Notification.new('Phone Link · ' + title)
        notice.set_body(message)
        notice.set_default_action('app.show')
        notice.set_priority(Gio.NotificationPriority.LOW)
        notice.add_button('Продолжить' if self.paused.is_set() else 'Пауза', 'app.pause-' + self.key)
        notice.add_button('Отменить', 'app.cancel-' + self.key)
        self.app.send_notification('files-' + self.key, notice)

    def control(self, action):
        if action == 'cancel':
            self.cancelled.set()
            self.paused.clear()
            message = 'Отмена…'
        elif self.paused.is_set():
            self.paused.clear()
            message = 'Продолжаем передачу…'
        else:
            self.paused.set()
            message = 'Пауза до 60 секунд · ' + self.message
        self.last = 0
        self.display(message)

    def checkpoint(self):
        stop = time.monotonic() + 60
        while self.paused.is_set() and not self.cancelled.wait(.2):
            if time.monotonic() >= stop:
                self.paused.clear()
        if self.cancelled.is_set():
            raise RuntimeError('Передача отменена. Для докачки отправьте файл повторно.')

    def finish(self):
        self.app.jobs.pop(self.key, None)
        self.app.withdraw_notification('files-' + self.key)
        self.app.release()


class Exchange:
    def setup_exchange(self):
        self.invitation = None
        self.jobs = {}
        self.clip_peer = self.clip_hash = self.clip_handler = None
        self.received = None
        self.quick = getattr(self, 'quick', None)
        for key in ('in', 'out'):
            for verb in ('pause', 'cancel'):
                action = Gio.SimpleAction.new(verb + '-' + key, None)
                action.connect('activate', lambda a, v, k=key, op=verb:
                               self.jobs[k].control(op) if k in self.jobs else None)
                self.add_action(action)
        for name in ('file', 'folder'):
            action = Gio.SimpleAction.new('open-' + name, None)
            action.connect('activate', lambda a, v, what=name: self.open_received(what))
            self.add_action(action)

    def open_received(self, what):
        path = self.received
        if path and path.is_file() and not path.is_symlink():
            try:
                Gio.AppInfo.launch_default_for_uri((path if what == 'file' else path.parent).as_uri(), None)
            except GLib.Error as error:
                self.notify_user('error', 'Не удалось открыть', str(error))

    def quick_send(self, address, paths):
        if address not in trust.devices():
            self.notify_user('files', 'Телефон больше не доверенный')
            return
        self.start_files(address, paths)

    def start_files(self, address, paths):
        if 'out' in self.jobs:
            self.notify_user('busy', 'Дождитесь окончания текущей отправки')
            return
        job = Job(self, 'out')
        def send():
            if not any(item['address'] == address for item in tether.phones()):
                raise RuntimeError('Проверьте Bluetooth и сопряжение с телефоном.')
            job.checkpoint()
            return direct.send_phone(address, paths, self.transfer_progress(job))
        self.background(send, lambda n, error: self.file_result(error or f'Отправлено файлов · {n}', error, job))

    def folder_send(self):
        dialog = Gtk.FileChooserDialog(title='Выберите папку', transient_for=self.window,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER)
        dialog.add_buttons('Отмена', Gtk.ResponseType.CANCEL, 'Выбрать', Gtk.ResponseType.ACCEPT)
        selected = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if selected:
            self.choose_android([selected])

    def reload_ring(self):
        target = self.ring_devices
        previous = target.get_active_id()
        target.remove_all()
        for address, item in trust.devices().items():
            if item.get('ring') is True:
                target.append(address, item['name'])
        if previous is None or not target.set_active_id(previous):
            target.set_active(0)
        if not target.get_active_id():
            target.append_text("Поиск выключен")
            target.set_active(0)

    def locate(self, start):
        peer = self.ring_devices.get_active_id()
        if not peer:
            self.permissions()
            return
        self.show_file_status('Соединение с телефоном…')
        self.background(lambda: companion.ring(peer, start),
                        lambda result, error: self.show_file_status(error or result))

    def permissions(self, *_):
        label, button = self.label, self.button
        dialog = Gtk.Dialog(title='Доверенные телефоны', transient_for=self.window, modal=True,
                            destroy_with_parent=True)
        dialog.set_default_size(470, 340)
        box = dialog.get_content_area()
        box.set_border_width(18)
        box.set_spacing(10)
        select = Gtk.ComboBoxText()
        box.add(select)
        auto = Gtk.CheckButton(label='Принимать файлы без подтверждения')
        clip = Gtk.CheckButton(label='Разрешить приём и отправку текста буфера')
        images = Gtk.CheckButton(label='Передавать картинки буфера до 4 МиБ')
        notify = Gtk.CheckButton(label='Показывать уведомления телефона на ПК')
        ring = Gtk.CheckButton(label='Разрешить поиск телефона со звуком')
        for widget in (auto, clip, images, notify, ring):
            box.add(widget)
        box.add(label('Сохранение добавит телефон в меню Nautilus, Caja и Dolphin. Автоприём и буфер включайте только для личных устройств.'))
        status = label('Поиск телефонов…')
        names = {}
        def changed(*_):
            item = trust.devices().get(select.get_active_id(), {})
            auto.set_active(bool(item.get('auto')))
            clip.set_active(bool(item.get('clip')))
            images.set_active(bool(item.get("images")))
            notify.set_active(bool(item.get('notify')))
            ring.set_active(bool(item.get('ring')))
            status.set_text('Доверенный телефон' if item else 'Доверие не установлено')
        select.connect('changed', changed)
        def loaded(items, error):
            if not dialog.get_visible():
                return
            names.update({k: v['name'] for k, v in trust.devices().items()})
            names.update({x['address']: x['name'] for x in items or [] if not tether.is_iphone(x)})
            for address, name in names.items():
                select.append(address, name + ' · ' + address)
            if names:
                select.set_active(0)
            else:
                status.set_text(error or 'Сначала выполните сопряжение Bluetooth.')
        def save(remove):
            peer = select.get_active_id()
            if peer not in names:
                return
            try:
                trust.save(peer, None if remove else names[peer], auto.get_active(), clip.get_active(),
                           notify.get_active(), ring.get_active(), images.get_active())
                if peer == self.clip_peer and (remove or not (clip.get_active() or images.get_active())):
                    self.stop_clip()
                self.reload_ring()
                self.sync.update()
                self.gallery.reload()
                self.camera.reload()
                changed()
                status.set_text('Доверие отозвано' if remove else 'Настройки сохранены')
            except (OSError, ValueError) as error:
                status.set_text(str(error))
        row = Gtk.Box(spacing=8)
        row.add(button('Доверять и сохранить', lambda _: save(False)))
        row.add(button('Отозвать доверие', lambda _: save(True)))
        box.add(row)
        box.add(label('Синхронизация передаёт выбранные типы данных, включая возможные пароли. Остановится при закрытии окна.'))
        row = Gtk.Box(spacing=8)
        def sync(once):
            peer = select.get_active_id()
            if not (trust.allowed(peer, 'clip') or trust.allowed(peer, 'images')):
                status.set_text('Выберите текст или картинки и сохраните настройки.')
                return
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            if once:
                self.read_clip(clipboard, peer, True)
                status.set_text('Читаем буфер…')
            else:
                self.stop_clip()
                self.clip_peer = peer
                self.clip_handler = clipboard.connect('owner-change', self.clip_changed)
                status.set_text('Синхронизация включена до закрытия основного окна')
                self.show_file_status('Буфер синхронизируется с ' + names[peer])
        row.add(button('Отправить буфер', lambda _: sync(True)))
        row.add(button('Синхронизировать', lambda _: sync(False)))
        row.add(button('Стоп', lambda _: (self.stop_clip(), status.set_text('Синхронизация остановлена'))))
        box.add(row)
        box.add(label('Для поиска и уведомлений также включите соответствующие разрешения в «Связке» на телефоне.'))
        box.add(status)
        dialog.add_button('Закрыть', Gtk.ResponseType.CLOSE)
        dialog.connect('response', lambda *_: dialog.destroy())
        dialog.show_all()
        self.background(tether.phones, loaded)

    def stop_clip(self):
        if self.clip_handler:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).disconnect(self.clip_handler)
        self.clip_handler = self.clip_peer = None

    def clip_changed(self, clipboard, *_):
        self.read_clip(clipboard, self.clip_peer, False)

    def read_clip(self, clipboard, peer, once):
        def image_ready(c, image, *_):
            if image is not None and trust.allowed(peer, 'images'):
                try:
                    self.push_clip(peer, png_bytes(image), once)
                except (ValueError, GLib.Error) as error:
                    self.notify_user('clip', 'Изображение не отправлено', str(error))
            elif trust.allowed(peer, 'clip'):
                c.request_text(lambda _, value, *a: self.push_clip(peer, value, once))
            elif once:
                self.notify_user('clip', 'Нет доступной картинки')
        if trust.allowed(peer, 'images'):
            clipboard.request_image(image_ready)
        else:
            image_ready(clipboard, None)

    def push_clip(self, peer, value, once):
        image = isinstance(value, bytes)
        permission = 'images' if image else 'clip'
        def enabled():
            return trust.allowed(peer, permission) and (once or peer == self.clip_peer)
        if not value or not enabled():
            return
        digest = hashlib.sha256(value if image else value.encode()).digest()
        if not once and digest == self.clip_hash:
            return
        self.clip_hash = digest
        def send():
            if not enabled():
                return
            if not any(item['address'] == peer for item in tether.phones()):
                raise RuntimeError('Телефон недоступен')
            direct.send_clip(peer, value)
        def finished(_, error):
            if error or once:
                self.notify_user('clip', 'Связка · Буфер', error or 'Буфер отправлен')
            self.release()
        self.hold()
        self.background(send, finished)

    def accept_clip(self, address, text):
        image = isinstance(text, bytes)
        key = 'images' if image else 'clip'
        if not trust.allowed(address, key):
            return False
        done, result = Event(), []
        def apply():
            try:
                if done.is_set() or not trust.allowed(address, key):
                    return
                target = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                if image:
                    direct.check_png(text)
                    loader = GdkPixbuf.PixbufLoader.new_with_type('png')
                    loader.write(text)
                    loader.close()
                    pixbuf = loader.get_pixbuf()
                    if pixbuf is None:
                        return
                    self.clip_hash = hashlib.sha256(png_bytes(pixbuf)).digest()
                    target.set_image(pixbuf)
                else:
                    self.clip_hash = hashlib.sha256(text.encode()).digest()
                    target.set_text(text, -1)
                self.notify_user('clip', 'Скопировано с телефона', address)
                result.append(True)
            except (ValueError, GLib.Error):
                pass
            finally:
                done.set()
        GLib.idle_add(apply)
        done.wait(8)
        done.set()
        return bool(result)

    def accept_handoff(self, address, text):
        if address not in trust.devices() or getattr(self, 'handoff', None):
            return False
        def show():
            if address not in trust.devices() or getattr(self, 'handoff', None):
                return
            dialog = Gtk.Dialog(title='Продолжить на ПК', transient_for=self.window)
            self.handoff = dialog
            dialog.set_application(self)
            box = dialog.get_content_area()
            box.set_border_width(18)
            box.set_spacing(12)
            box.add(self.label('С телефона · ' + address))
            scroll = Gtk.ScrolledWindow()
            scroll.set_size_request(430, 160)
            preview = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
            preview.get_buffer().set_text(text)
            scroll.add(preview)
            box.add(scroll)
            dialog.add_button('Отклонить', Gtk.ResponseType.CANCEL)
            dialog.add_button('Копировать', Gtk.ResponseType.APPLY)
            if web_link(text):
                box.add(self.label('Сайт · ' + urlsplit(text).hostname))
                dialog.add_button('Открыть в браузере', Gtk.ResponseType.OK)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
            def respond(_, answer):
                dialog.destroy()
                if address not in trust.devices():
                    return
                if answer == Gtk.ResponseType.OK and web_link(text):
                    try:
                        Gio.AppInfo.launch_default_for_uri(text, None)
                    except GLib.Error as error:
                        self.notify_user('clip', 'Не удалось открыть ссылку', str(error))
                elif answer == Gtk.ResponseType.APPLY:
                    self.clip_hash = hashlib.sha256(text.encode()).digest()
                    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
            dialog.connect('response', respond)
            dialog.connect('destroy', lambda *_: setattr(self, 'handoff', None))
            dialog.show_all()
            dialog.present()
        GLib.idle_add(show)
        return True

    def pairing(self, *_):
        from gi.repository import GdkPixbuf
        dialog = Gtk.Dialog(title='Подключить телефон', transient_for=self.window, modal=True,
                            destroy_with_parent=True)
        dialog.set_default_size(420, 400)
        dialog.add_button('Закрыть', Gtk.ResponseType.CLOSE)
        box = dialog.get_content_area()
        box.set_border_width(20)
        box.set_spacing(12)
        code = Gtk.Image()
        message = self.label('Проверяем Bluetooth…')
        box.add(code)
        box.add(message)

        def close(*_):
            if self.invitation and self.invitation.dialog == dialog:
                self.invitation.token = None
                self.invitation = None

        def tick():
            item = self.invitation
            if not item or item.dialog != dialog:
                return False
            left = int(item.deadline - time.monotonic())
            if left <= 0:
                close()
                code.clear()
                message.set_text('Код истёк. Закройте окно и запросите новый.')
                return False
            message.set_text(f'В «Связке» нажмите «Сканировать QR-код». Сверьте адрес ПК и подтвердите сопряжение.\n\n{item.adapter}   ·   Осталось {left} с')
            return True

        def adapter():
            tree = tether.objects(Gio.bus_get_sync(Gio.BusType.SYSTEM, None))
            for device in tree.values():
                info = device.get(tether.ADAPTER, {})
                if info.get('Powered') and info.get('Address'):
                    return info['Address'].upper()
            raise RuntimeError('Включите Bluetooth и откройте настройки сопряжения ПК.')

        def ready(address, error):
            if not dialog.get_visible():
                return
            if error or not getattr(self, 'inbox', None) or not self.inbox.owner:
                message.set_text(error or 'Служба Bluetooth недоступна. Проверьте BlueZ.')
                return
            item = companion.Invitation(address)
            item.dialog = dialog
            self.invitation = item
            loader = GdkPixbuf.PixbufLoader.new_with_type('png')
            loader.write(item.png())
            loader.close()
            code.set_from_pixbuf(loader.get_pixbuf())
            tick()
            GLib.timeout_add_seconds(1, tick)

        dialog.connect('destroy', close)
        dialog.connect('response', lambda *_: dialog.destroy())
        dialog.show_all()
        self.background(adapter, ready)

    def accept_control(self, peer, magic, fields):
        done = Event()
        accepted = []
        expires = time.monotonic() + 40

        def decide():
            if done.is_set():
                return
            try:
                if magic == companion.PAIR:
                    invite = self.invitation
                    if not invite or not invite.valid(fields[0]):
                        return
                    query = Gtk.MessageDialog(transient_for=invite.dialog, modal=True,
                        destroy_with_parent=True, text='Доверять этому телефону?')
                    query.format_secondary_text(peer + '\nСверьте адрес. Быстрая отправка станет доступна из файлового менеджера. Дополнительные разрешения задаются отдельно.')
                    query.add_buttons('Отмена', Gtk.ResponseType.CANCEL, 'Подключить', Gtk.ResponseType.OK)
                    def expire_query():
                        if query.get_visible():
                            query.response(Gtk.ResponseType.CANCEL)
                        return False
                    GLib.timeout_add_seconds(39, expire_query)
                    answer = query.run()
                    query.destroy()
                    if self.invitation is not invite or not invite.valid(fields[0]):
                        return
                    invite.token = None
                    invite.dialog.destroy()
                    if answer != Gtk.ResponseType.OK or done.is_set() or time.monotonic() >= expires:
                        return
                    if peer not in trust.devices():
                        trust.save(peer, 'Android ' + peer[-5:])
                    self.gallery.reload()
                    self.camera.reload()
                    self.show_file_status('Подключён телефон · ' + peer)
                else:
                    if not trust.allowed(peer, 'notify'):
                        return
                    key = companion.notice_key(peer, fields[0])
                    if magic == companion.REMOVE:
                        self.withdraw_notification(key)
                    else:
                        self.notify_user(key, 'Android · ' + fields[1][:80], fields[2][:280] or 'Новое уведомление')
                accepted.append(True)
            except (OSError, ValueError, GLib.Error) as error:
                self.notify_user('control-error', 'Связка', str(error))
            finally:
                done.set()

        GLib.idle_add(decide)
        done.wait(40)
        done.set()
        return bool(accepted)
