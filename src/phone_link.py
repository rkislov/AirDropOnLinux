#!/usr/bin/python3
from pathlib import Path
import json
import subprocess
import sys

# Gtk.init consumes the file-manager argument separator on import.
_original_argv = sys.argv.copy()
from threading import Event, Thread
import time
import direct
import trust

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango

import gallery
import webcam
import continuity
import tether
import relay
from airdrop import OwlyProcess
from integration import diagnostics, enable_icons
from network import NearbyPhones, tag_hotspot, wifi_profiles
from exchange import Exchange, Job
from sharing import Inbox, local_files

APP_ID = "ru.altlinux.PhoneLink"
MUTE_FILE = Path(GLib.get_user_config_dir()) / "alt-phone-link" / "mute-nearby"


def label(text=""):
    widget = Gtk.Label(label=text, xalign=0, wrap=True)
    return widget


def button(text, callback):
    widget = Gtk.Button(label=text)
    widget.connect("clicked", callback)
    return widget


def background(action, callback):
    def run():
        # libnm dispatches to the thread-default context. GTK owns the main one.
        context = GLib.MainContext.new()
        context.push_thread_default()
        try:
            result = action()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, GLib.Error) as error:
            GLib.idle_add(callback, None, str(error))
        else:
            GLib.idle_add(callback, result, None)
        finally:
            context.pop_thread_default()

    Thread(target=run, daemon=True).start()


class PhoneLink(Gtk.Application, Exchange):
    background = staticmethod(background)
    label = staticmethod(label)
    button = staticmethod(button)

    def __init__(self, watch=False):
        flags = Gio.ApplicationFlags.HANDLES_OPEN
        if watch:
            flags |= Gio.ApplicationFlags.IS_SERVICE
        super().__init__(application_id=APP_ID, flags=flags)
        self.internet = None
        self.request = None
        self.connecting = False
        self.watch = watch
        self.pending = []
        self.nearby = []
        self.monitor = None
        self.window = None
        self.processes = {}
        self.prompts = {}
        self.receiver_ready = False
        self.stopping_radio = None
        self.network_busy = False
        self.marked = set()

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.setup_exchange()
        self.sync = gallery.Sync(self)
        bus = self.get_dbus_connection()
        if bus:
            info = Gio.DBusNodeInfo.new_for_xml(
                '<node><interface name="ru.altlinux.PhoneLink.Status"><method name="Read">'
                '<arg type="s" direction="out"/></method></interface></node>')
            self.status_id = bus.register_object(tether.STATUS_PATH, info.interfaces[0], self.read_status)
        if self.watch:
            self.hold()
        show = Gio.SimpleAction.new("show", None)
        show.connect("activate", lambda *_: self.activate())
        self.add_action(show)
        modem = Gio.SimpleAction.new("tether", GLib.VariantType.new("s"))
        modem.connect("activate", lambda _, value: self.start_tether(value.get_string()))
        self.add_action(modem)
        try:
            self.system_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.inbox = Inbox(self.system_bus, self.incoming)
            self.sleep_signal = self.system_bus.signal_subscribe(
                "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, self.prepare_sleep)
            self.monitor = NearbyPhones(self.nearby_changed)
        except GLib.Error as error:
            print(error, file=sys.stderr)

    def prepare_sleep(self, bus, sender, path, interface, signal, parameters):
        if not parameters.unpack()[0]:
            self.sync.wake()
        if self.internet:
            self.internet.prepare_sleep(parameters.unpack()[0])

    def read_status(self, bus, sender, path, interface, method, parameters, invocation):
        data = self.internet.snapshot() if self.internet else {}
        invocation.return_value(GLib.Variant('(s)', (json.dumps(data),)))

    def notify_user(self, key, title, body=""):
        notice = Gio.Notification.new(title)
        if body:
            notice.set_body(body)
        notice.set_default_action("app.show")
        self.send_notification(key, notice)

    def nearby_changed(self, names, arrivals):
        self.nearby = names
        if self.window:
            self.show_nearby()
        if arrivals and not MUTE_FILE.exists():
            self.notify_user("nearby", "Возможные точки доступа телефонов",
                             ", ".join(" ".join(name.split()) for name in arrivals[:4]))
        elif not names:
            self.withdraw_notification("nearby")

    def show_nearby(self):
        names = [" ".join(name.split()) for name in self.nearby]
        self.nearby_label.set_text("В зоне действия Wi-Fi: " + ", ".join(names)
                                   if names else "Точки доступа телефонов пока не обнаружены.")

    def notifications_changed(self, control):
        try:
            if control.get_active():
                MUTE_FILE.unlink(missing_ok=True)
            else:
                MUTE_FILE.parent.mkdir(parents=True, exist_ok=True)
                MUTE_FILE.touch()
                self.withdraw_notification("nearby")
        except OSError as error:
            self.network_status.set_text(f"Не удалось сохранить настройку. {error}")

    def do_open(self, files, count, hint):
        if hint and hint.startswith('quick-'):
            self.quick_send(hint[6:], [f.get_path() for f in files if f.get_path()])
            return
        self.activate()
        try:
            paths = local_files(files)
        except ValueError as error:
            self.notify_user("share", "Невозможно отправить файлы", str(error))
            self.tabs.set_current_page(0)
            self.network_status.set_text(str(error))
            return
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                   destroy_with_parent=True, text="Отправить на телефон")
        names = "\n".join(Path(path).name for path in paths[:5])
        if len(paths) > 5:
            names += f"\n… и ещё {len(paths) - 5}"
        dialog.format_secondary_text(names)
        dialog.add_button("Отмена", Gtk.ResponseType.CANCEL)
        if all(Path(path).is_file() for path in paths):
            dialog.add_button("AirDrop", 1)
        dialog.add_button("Android", 2)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def selected(_, response):
            dialog.destroy()
            if response == 1:
                self.tabs.set_current_page(1)
                self.set_pending(paths)
                if "radio" not in self.processes:
                    self.airdrop_status.set_text("Включите AirDrop для поиска получателя.")
                if self.receiver_ready and "browse" not in self.processes:
                    self.scan(None)
            elif response == 2:
                self.tabs.set_current_page(2)
                self.choose_android(paths)

        dialog.connect("response", selected)
        dialog.show()

    def set_pending(self, paths):
        self.pending = paths
        self.pending_label.set_text("Выбрано файлов: " + str(len(paths)) + " · " +
                                    ", ".join(Path(path).name for path in paths[:3]))
        self.pending_row.set_visible(bool(paths))
        self.send_button.set_label("Отправить" if paths else "Выбрать файлы…")

    def start_tether(self, address):
        if self.connecting:
            return
        if self.internet and self.internet.address == address:
            Thread(target=self.internet.stop, daemon=True).start()
            return
        self.connecting = True
        self.hold()
        self.notify_user("modem", "Подключение к телефону…")

        def finished(name, error):
            self.connecting = False
            if isinstance(name, relay.Connection):
                self.internet = name
                self.notify_user("modem", "Интернет телефона · Bluetooth",
                                 ("Вся система" if name.routed else "SOCKS5 127.0.0.1:10861") +
                                 " · повторное нажатие отключит канал")
                if name.dead.is_set():
                    changed(name, None)
                return
            self.notify_user("modem", "Ошибка подключения" if error else "Модем подключён",
                             error or name)
            self.release()

        def manual():
            GLib.idle_add(self.notify_user, "modem", "Нужно включить точку на Android",
                          "Откройте уведомление Phone Link на телефоне. Ждём сеть 35 секунд.")

        def changed(session, message):
            if session is not self.internet:
                return
            if message:
                self.notify_user("modem", message, "Вся система" if session.routed else "SOCKS5 127.0.0.1:10861")
            else:
                self.internet = None
                self.notify_user("modem", "Интернет телефона отключён")
                self.release()

        def connect():
            target = tether.bindings().get(address)
            if target not in (tether.RELAY, tether.SYSTEM):
                return tether.connect(address, manual)
            if self.internet:
                raise RuntimeError("Сначала отключите другой телефон.")
            if not any(p["address"] == address for p in tether.phones()):
                raise RuntimeError("Проверьте Bluetooth и сопряжение с телефоном.")
            session = relay.Connection(address, lambda msg: GLib.idle_add(changed, session, msg),
                                       routed=target == tether.SYSTEM,
                                       allowed=lambda: tether.still_selected(address, target))
            session.start()
            return session

        background(connect, finished)

    def do_activate(self):
        if self.quick:
            address, paths = self.quick
            self.quick = None
            self.quick_send(address, paths)
            return
        if self.request:
            address, self.request = self.request, None
            self.start_tether(address)
            return
        if self.window is None:
            self.build_window()
        self.refresh_network()
        self.window.present()

    def build_window(self):
        self.window = Gtk.ApplicationWindow(application=self, title="Связка")
        self.window.set_default_size(900, 590)
        self.window.set_name('svyazka')
        css = Gtk.CssProvider()
        css.load_from_data(b"""
            #svyazka notebook { border: none; }
            #svyazka notebook > header { background: #102f49; padding: 18px 9px; }
            #svyazka tab { padding: 15px 19px; margin: 3px; border-radius: 12px; box-shadow: none; }
            #svyazka tab label { color: #daf1fa; font-weight: bold; }
            #svyazka tab:checked { background: #196658; }
            #svyazka tab:checked label { color: white; }
            #svyazka button { padding: 9px 13px; border-radius: 10px; }
            #svyazka .hero { background: #123f5f; color: white; padding: 18px; border-radius: 15px; }
            #svyazka .hero label { color: white; }
            #svyazka .hero button label { color: #0a3745; }
            #svyazka .hero button { background: #72ecd2; color: #0a3745; border: 0; text-shadow: none; }
            #svyazka .hero button:hover { background: #adffeb; }
        """)
        Gtk.StyleContext.add_provider_for_screen(self.window.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window.connect('destroy', lambda win: Gtk.StyleContext.remove_provider_for_screen(win.get_screen(), css))
        self.window.connect("destroy", self.close_window)
        self.window.connect("delete-event", self.hide_receiver)
        header = Gtk.HeaderBar(title="Связка", show_close_button=True)
        self.window.set_titlebar(header)

        self.tabs = tabs = Gtk.Notebook(tab_pos=Gtk.PositionType.LEFT)
        header.set_subtitle("Android и Linux   ·   0.10.0")
        self.window.add(tabs)
        internet = self.page(tabs, "Режим модема")
        internet.pack_start(label("Ищите значок колец в меню Wi-Fi. Телефоны определяются по имени сети. Для сохранённых сетей можно изменить отметку вручную."), False, False, 0)
        self.nearby_label = label()
        self.nearby_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.show_nearby()
        internet.pack_start(self.nearby_label, False, False, 0)
        self.notify_nearby = Gtk.CheckButton(label="Уведомлять о появлении точек доступа телефонов")
        self.notify_nearby.set_active(not MUTE_FILE.exists())
        self.notify_nearby.connect("toggled", self.notifications_changed)
        internet.pack_start(self.notify_nearby, False, False, 0)
        self.wifi = Gtk.ComboBoxText()
        internet.pack_start(self.wifi, False, False, 0)
        tagging = Gtk.Box(spacing=8)
        self.tag_button = button("Отметить как режим модема", lambda _: self.mark_hotspot(True))
        self.untag_button = button("Снять отметку", lambda _: self.mark_hotspot(False))
        self.reload_button = button("Обновить список", lambda _: self.refresh_network())
        for control in (self.tag_button, self.untag_button, self.reload_button):
            tagging.pack_start(control, False, False, 0)
        internet.pack_start(tagging, False, False, 0)
        self.wifi.connect("changed", lambda _: self.update_network_controls())
        self.network_status = label()
        internet.pack_start(self.network_status, False, False, 0)
        internet.pack_start(label(tether.IPHONE_HELP), False, False, 0)
        internet.pack_start(label("После установки пакета заново войдите в сеанс GNOME или KDE. Для запуска модема из меню сети откройте вкладку Bluetooth."), False, False, 0)

        airdrop = self.page(tabs, "AirDrop")
        airdrop.pack_start(label("Для отправки на iPhone включите видимость AirDrop «Для всех на 10 минут». Некоторые Wi‑Fi-адаптеры отключают обычную сеть на время сеанса."), False, False, 0)
        self.folder = Gtk.FileChooserButton(title="Папка для входящих файлов", action=Gtk.FileChooserAction.SELECT_FOLDER)
        downloads = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        self.folder.set_filename(downloads if downloads and Path(downloads).is_dir() else str(Path.home()))
        airdrop.pack_start(self.folder, False, False, 0)
        controls = Gtk.Box(spacing=8)
        self.radio_button = button("Включить AirDrop", self.toggle_radio)
        self.scan_button = button("Найти устройства", self.scan)
        controls.pack_start(self.radio_button, False, False, 0)
        controls.pack_start(self.scan_button, False, False, 0)
        airdrop.pack_start(controls, False, False, 0)
        self.receivers = Gtk.ComboBoxText()
        self.send_button = button("Выбрать файлы…", self.send)
        self.network_row(airdrop, "Получатель", self.receivers, self.send_button)
        self.receivers.connect("changed", lambda _: self.update_airdrop_controls())
        self.pending_row = Gtk.Box(spacing=8)
        self.pending_label = label()
        self.pending_label.set_max_width_chars(44)
        self.pending_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.pending_row.pack_start(self.pending_label, True, True, 0)
        self.pending_row.pack_start(button("Сбросить", lambda _: self.set_pending([])), False, False, 0)
        airdrop.pack_start(self.pending_row, False, False, 0)
        self.airdrop_status = label()
        airdrop.pack_start(self.airdrop_status, False, False, 0)
        self.keep_running = Gtk.CheckButton(label="При закрытии окна оставлять AirDrop включённым")
        airdrop.pack_start(self.keep_running, False, False, 0)
        self.update_airdrop_controls()

        android = self.page(tabs, "Android")
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hero.get_style_context().add_class('hero')
        title = label()
        title.set_markup('<span size="xx-large" weight="bold">Телефон и Linux</span>')
        hero.add(title)
        hero.add(label('Откройте «Связку» на телефоне и отсканируйте код. Можно также выбрать сопряжённый ПК вручную.'))
        hero.add(button('Показать QR-код', self.pairing))
        android.pack_start(hero, False, False, 0)
        row = Gtk.Box(spacing=12, homogeneous=True)
        row.add(button("Отправить файлы…", lambda _: self.choose_android(self.choose_files())))
        row.add(button("Отправить папку…", lambda _: self.folder_send()))
        android.pack_start(row, False, False, 0)
        android.pack_start(button("Доверенные телефоны, уведомления и буфер обмена…", self.permissions), False, False, 0)
        search = Gtk.Box(spacing=10)
        self.ring_devices = Gtk.ComboBoxText()
        search.pack_start(self.ring_devices, True, True, 0)
        search.add(button('Найти телефон', lambda _: self.locate(True)))
        search.add(button('Остановить звук', lambda _: self.locate(False)))
        android.pack_start(search, False, False, 0)
        self.reload_ring()
        android.pack_start(button("Мой телефон  ·  Галерея и файлы", lambda _: tabs.set_current_page(5)), False, False, 0)
        android.pack_start(label('Включите поиск и уведомления на обоих устройствах. Для передачи файлов с ускорением оставьте Wi-Fi включённым.'), False, False, 0)
        self.file_status = label()
        android.pack_start(self.file_status, False, False, 0)

        bt = self.page(tabs, "Bluetooth")
        bt.pack_start(label("Откройте «Связку» на Android и разрешите мобильный интернет. Режим «Интернет для всей системы» подключает приложения через NetworkManager без настройки прокси. После обрыва подключение восстановится автоматически. Повторный выбор телефона отменяет восстановление или отключает канал."), False, False, 0)
        self.phone = Gtk.ComboBoxText()
        self.phone.connect("changed", self.select_phone)
        self.network_row(bt, "Телефон", self.phone, button("Обновить", self.load_phones))
        self.target = Gtk.ComboBoxText()
        self.network_row(bt, "Подключение из меню сети", self.target, button("Сохранить", self.save_phone))
        bt.pack_start(label("Android · Wi-Fi или Bluetooth подключает выбранную сеть, если она доступна. Иначе используется Bluetooth-модем того же телефона. Оставьте его включённым для этого режима."), False, False, 0)
        bt.pack_start(label(tether.IPHONE_HELP), False, False, 0)
        bt.pack_start(label("Режим «Автоматизация» рассчитан на сценарий включения точки доступа при соединении Bluetooth с этим ПК. Возможно переключение звука."), False, False, 0)
        self.bt_status = label()
        bt.pack_start(self.bt_status, False, False, 0)
        tabs.connect("switch-page", lambda _, page, index: self.load_phones() if index == 3 else None)

        checks = self.page(tabs, "Диагностика")
        self.check_button = button("Проверить систему", self.check_system)
        self.report = label("Проверка покажет состояние NetworkManager, Bluetooth и отчёт owly doctor.")
        self.report.set_selectable(True)
        checks.pack_start(self.check_button, False, False, 0)
        checks.pack_start(self.report, False, False, 0)
        checks.pack_start(label("Instant Hotspot · эксперимент 0.6\nПроверка ищет сигнал модема и доступные сети Wi-Fi независимо друг от друга. Модем на iPhone не включается."), False, False, 0)
        self.probe_button = button("Проверить Continuity за 12 секунд", self.probe)
        checks.pack_start(self.probe_button, False, False, 0)
        self.probe_report = label()
        checks.pack_start(self.probe_report, False, False, 0)
        self.probe_wifi = Gtk.ComboBoxText()
        self.join_button = button("Подключиться по Wi-Fi", self.join_visible)
        self.join_button.set_sensitive(False)
        self.probe_wifi.connect("changed", lambda combo:
                                self.join_button.set_sensitive(bool(combo.get_active_id())))
        self.network_row(checks, "Доступные сохранённые сети модемов", self.probe_wifi, self.join_button)
        self.update_network_controls()
        checks.pack_start(Gtk.LinkButton.new_with_label("https://github.com/rkislov/AirDropOnLinux/releases/latest",
                          "Проверить обновления на GitHub · 0.10.0"), False, False, 0)
        self.gallery = gallery.Gallery(self, self.page(tabs, "Мой телефон"))
        self.camera = webcam.Panel(self, self.page(tabs, "Веб-камера"))
        self.window.show_all()
        tabs.set_current_page(2)
        self.set_pending([])

    def select_phone(self, _):
        address = self.phone.get_active_id()
        if address:
            target = self.saved.get(address) or "pan"
            if not self.target.set_active_id(target):
                self.target.set_active(-1)
                self.bt_status.set_text("Сохранённая сеть недоступна. Выберите другую.")

    def load_phones(self, *_):
        self.phone.remove_all()
        self.target.remove_all()
        self.bt_status.set_text("Поиск сопряжённых телефонов…")

        def loaded(result, error):
            if not self.window:
                return
            if error:
                self.bt_status.set_text(error)
                return
            phones, profiles = result
            self.saved = {p["address"]: p["profile"] for p in phones}
            self.target.remove_all()
            self.target.append(tether.SYSTEM, "Android · Интернет для всей системы (NetworkManager)")
            self.target.append(tether.RELAY, "Android · Интернет Bluetooth → Wi-Fi (SOCKS5)")
            self.target.append("pan", "Bluetooth-модем (PAN)")
            for p in profiles:
                self.target.append(tether.WAKE + p.uuid, f"Android · Включить модем · {p.name} ({p.uuid[:8]})")
            for p in profiles:
                self.target.append(tether.ANDROID + p.uuid, f"Android · Wi-Fi или Bluetooth · {p.name} ({p.uuid[:8]})")
            for p in profiles:
                self.target.append(p.uuid, f"Автоматизация · {p.name} ({p.uuid[:8]})")
            self.phone.remove_all()
            self.bt_status.set_text("" if phones else "Включите Bluetooth и выполните сопряжение.")
            for p in phones:
                self.phone.append(p["address"], p["name"] + " · " + p["address"])
            self.phone.set_active(0)

        background(lambda: (tether.phones(), wifi_profiles()), loaded)

    def save_phone(self, _):
        address, target = self.phone.get_active_id(), self.target.get_active_id()
        if not address or not target:
            return
        try:
            selected = None if target == "pan" else target
            tether.save(address, selected)
            self.saved[address] = selected
            self.bt_status.set_text("Сохранено. Откройте меню сети и выберите телефон.")
        except (OSError, GLib.Error, RuntimeError) as error:
            self.bt_status.set_text(str(error))

    def probe(self, control):
        control.set_sensitive(False)
        self.probe_wifi.remove_all()
        self.probe_report.set_text("Ожидаем сообщения Bluetooth и проверяем Wi-Fi…")
        self.hold()

        def finished(result, error):
            self.release()
            if not self.window or control is not self.probe_button:
                return
            control.set_sensitive(True)
            if error:
                self.probe_report.set_text(error)
                return
            self.probe_report.set_text(continuity.describe(*result))
            for profile in result[1]:
                self.probe_wifi.append(profile.uuid, f"{profile.name} ({profile.uuid[:8]})")

        background(continuity.observe, finished)

    def join_visible(self, control):
        target = self.probe_wifi.get_active_id()
        if not target:
            return
        control.set_sensitive(False)
        self.probe_button.set_sensitive(False)
        self.probe_wifi.set_sensitive(False)
        self.probe_report.set_text("Подключаем выбранный профиль NetworkManager…")
        self.hold()

        def finished(name, error):
            self.release()
            if not self.window or control is not self.join_button:
                return
            self.probe_button.set_sensitive(True)
            self.probe_wifi.set_sensitive(True)
            control.set_sensitive(True)
            self.probe_report.set_text(error or f"Подключена сеть Wi-Fi «{name}».")

        background(lambda: continuity.join(target), finished)

    def check_system(self, _):
        self.check_button.set_sensitive(False)
        self.report.set_text("Проверяем систему…")

        def finished(report, error):
            if self.window:
                self.check_button.set_sensitive(True)
                self.report.set_text(error or (report + "\n" + getattr(getattr(self, "inbox", None), "status", "Нет системной шины")))

        background(diagnostics, finished)

    def hide_receiver(self, *_):
        self.stop_clip()
        self.camera.stop()
        if self.keep_running.get_active() and self.receiver_ready and not self.prompts:
            self.window.hide()
            self.send_notification("receiver", Gio.Notification.new(
                "AirDrop включён. Для отключения откройте «Связь с телефоном»."))
            return True
        return False

    def page(self, tabs, title):
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=20)
        scroll.add(content)
        tabs.append_page(scroll, Gtk.Label(label=title))
        return content

    def network_row(self, parent, title, combo, action):
        parent.pack_start(label(title), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(combo, True, True, 0)
        row.pack_start(action, False, False, 0)
        parent.pack_start(row, False, False, 0)

    def refresh_network(self):
        if self.network_busy:
            return
        self.network_busy = True
        self.update_network_controls()

        def finished(profiles, error):
            self.network_busy = False
            if self.window is None:
                return
            current = self.wifi.get_active_id()
            self.marked = {p.uuid for p in profiles or [] if p.marked}
            self.wifi.remove_all()
            for profile in profiles or []:
                suffix = "  ·  авто" if profile.automatic else "  ·  модем" if profile.marked else ""
                self.wifi.append(profile.uuid, profile.name + suffix)
            if current:
                self.wifi.set_active_id(current)
            if self.wifi.get_active() == -1 and profiles and len(profiles) == 1:
                self.wifi.set_active(0)
            message = f"Список профилей недоступен. {error}" if error else ""
            if not error and not profiles:
                message = "В NetworkManager пока нет сохранённых Wi‑Fi-сетей."
            self.network_status.set_text(message)
            self.update_network_controls()

        background(wifi_profiles, finished)

    def update_network_controls(self):
        selected = bool(self.wifi.get_active_id()) and not self.network_busy
        marked = self.wifi.get_active_id() in self.marked
        self.tag_button.set_sensitive(selected and not marked)
        self.untag_button.set_sensitive(selected and marked)
        self.reload_button.set_sensitive(not self.network_busy)

    def mark_hotspot(self, enabled):
        uuid = self.wifi.get_active_id()
        if self.network_busy or not uuid:
            return
        self.network_busy = True
        self.update_network_controls()

        def finished(_, error):
            self.network_busy = False
            if self.window is None:
                return
            if error:
                message = f"Не удалось сохранить отметку. {error}"
            else:
                message = "Сеть отмечена как режим модема." if enabled else "Отметка снята."
                self.refresh_network()
                if self.monitor:
                    self.monitor.schedule()
            self.network_status.set_text(message)
            self.update_network_controls()

        background(lambda: tag_hotspot(uuid, enabled), finished)

    def choose_android(self, paths):
        if not paths:
            return
        dialog = Gtk.Dialog(title="Передача на Android", transient_for=self.window, modal=True,
                            destroy_with_parent=True)
        dialog.add_button("Отмена", Gtk.ResponseType.CANCEL)
        send = dialog.add_button("Отправить", Gtk.ResponseType.ACCEPT)
        send.set_sensitive(False)
        content = dialog.get_content_area()
        content.set_border_width(16)
        content.set_spacing(12)
        content.pack_start(label(f"Файлов · {len(paths)}\n" + "\n".join(Path(p).name for p in paths[:4])), False, False, 0)
        phones = Gtk.ComboBoxText()
        content.pack_start(phones, False, False, 0)
        status = label("Поиск сопряжённых телефонов…")
        content.pack_start(status, False, False, 0)
        phones.connect("changed", lambda box: send.set_sensitive(bool(box.get_active_id())))

        def loaded(items, error):
            if not dialog.get_visible():
                return
            for item in items or []:
                phones.append(item["address"], item["name"] + " · " + item["address"])
            if items and len(items) == 1:
                phones.set_active(0)
            status.set_text(error or ("Выберите получателя." if items else "Включите Bluetooth и выполните сопряжение."))

        def selected(_, response):
            address = phones.get_active_id()
            dialog.destroy()
            if response != Gtk.ResponseType.ACCEPT or not address:
                return
            self.start_files(address, paths)

        dialog.connect("response", selected)
        dialog.show_all()
        background(tether.phones, loaded)

    def transfer_progress(self, job):
        last = started = base = 0
        current = None
        def update(name, done, size, fast):
            nonlocal last, started, base, current
            job.checkpoint()
            now = time.monotonic()
            if current != (name, fast) or done < base or not started:
                current, started, base, last = (name, fast), now, done, 0
            if now - last > .4 or done == size:
                last = now
                value = f"{done * 100 // size}%" if size > 0 else GLib.format_size(done)
                rate = int((done - base) / max(.001, now - started))
                if rate > 0:
                    value += f" · {GLib.format_size(rate)}/с"
                    if size >= 0:
                        minutes, seconds = divmod((size - done + rate - 1) // rate, 60)
                        value += f" · осталось {minutes}:{seconds:02d}"
                mode = "Wi-Fi Direct" if fast == "direct" else "Wi-Fi" if fast else "Bluetooth"
                GLib.idle_add(job.display, f"{name} · {mode} · {value}")
            if done == size:
                started = 0
        return update

    def show_file_status(self, message):
        if self.window:
            self.file_status.set_text(message)

    def file_result(self, message, error, job, saved=None):
        self.show_file_status(message)
        if saved:
            self.received = saved[-1]
            notice = Gio.Notification.new("Файлы получены")
            notice.set_body(message)
            notice.set_default_action("app.open-folder")
            if len(saved) == 1 and self.received.suffix.lower() not in ('.desktop', '.sh', '.exe'):
                notice.add_button("Открыть файл", "app.open-file")
            notice.add_button("Показать в папке", "app.open-folder")
            self.send_notification("files", notice)
        else:
            self.notify_user("files", "Ошибка передачи" if error else "Phone Link · Файлы", message)
        job.finish()

    def incoming(self, inbox, device, link):
        job = Job(self, 'in')
        folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
                      or Path.home() / "Downloads") / "Phone Link"

        def confirm(address, entries):
            if trust.allowed(address, 'auto'):
                return True
            answered = Event()
            accepted = []
            def ask():
                if answered.is_set():
                    return
                self.activate()
                self.tabs.set_current_page(2)
                dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                           destroy_with_parent=True, text=f"Принять файлы от {address}?")
                dialog.format_secondary_text(f"Файлов · {len(entries)}\n{folder}")
                view = Gtk.ScrolledWindow(min_content_width=380, min_content_height=140)
                view.add_with_viewport(label("\n".join(
                    f"{name} · {GLib.format_size(size) if size >= 0 else 'размер неизвестен'}"
                    for name, size in entries)))
                dialog.get_content_area().pack_start(view, True, True, 6)
                dialog.add_button("Отклонить", Gtk.ResponseType.CANCEL)
                dialog.add_button("Принять", Gtk.ResponseType.ACCEPT)
                dialog.set_default_response(Gtk.ResponseType.CANCEL)
                def respond(_, response):
                    if response == Gtk.ResponseType.ACCEPT:
                        accepted.append(True)
                    dialog.destroy()
                dialog.connect("response", respond)
                dialog.connect("destroy", lambda *_: answered.set())
                dialog.show_all()
                self.notify_user("incoming", "Android · Входящие файлы", "Подтвердите приём в Phone Link.")
                def expire():
                    if not answered.is_set():
                        dialog.destroy()
                    return False
                GLib.timeout_add_seconds(90, expire)
            GLib.idle_add(ask)
            if not answered.wait(92):
                answered.set()
                return False
            return bool(accepted)

        def receive():
            with link:
                address = inbox.peer(device, link)
                return direct.receive(link, folder, lambda files: confirm(address, files), self.transfer_progress(job), address, self.accept_clip, self.accept_control,
                                      handoff=self.accept_handoff)

        def finished(paths, error):
            inbox.active = None
            self.withdraw_notification("incoming")
            if paths is None and not error:
                job.finish()
                return
            message = f"Получено файлов · {len(paths)} · {folder}" if paths else "Приём отменён"
            self.file_result(error or message, error, job, paths)

        background(receive, finished)

    def toggle_radio(self, _):
        if "radio" in self.processes:
            self.airdrop_status.set_text("Завершение AirDrop…")
            self.stop_airdrop()
            return
        if self.start_process("radio", ["radio", "up", "--json"]):
            self.airdrop_status.set_text("Подготовка Wi‑Fi…")

    def start_process(self, role, args):
        try:
            self.processes[role] = OwlyProcess(
                args,
                lambda process, data: self.owly_event(role, process, data),
                lambda process, code, error: self.owly_finished(role, process, code, error),
            )
        except OSError as error:
            self.notify_user("error", "Не удалось запустить AirDrop")
            self.airdrop_status.set_text(f"Не удалось запустить Owly. {error}")
            return False
        self.update_airdrop_controls()
        return True

    def owly_event(self, role, process, data):
        if self.processes.get(role) is not process:
            return
        event = data.get("event")
        if role == "radio" and event == "ready":
            directory = self.folder.get_filename()
            if not directory:
                self.airdrop_status.set_text("Выберите папку для входящих файлов.")
                self.stop_airdrop()
            elif not self.start_process("receive", ["receive", "--json", "--dir", directory]):
                self.stop_airdrop()
        elif role == "browse" and event == "receiver":
            self.receivers.append(data["id"], data["name"])
            if self.receivers.get_active() == -1:
                self.receivers.set_active(0)
        elif role == "receive":
            if event == "ready":
                self.receiver_ready = True
                self.update_airdrop_controls()
                self.airdrop_status.set_text("AirDrop включён. Можно принимать файлы.")
                self.scan(None)
            elif event == "request":
                self.notify_user("request", "Входящий запрос AirDrop", "Подтвердите приём в приложении.")
                self.prompt_transfer(process, data)
            elif event == "withdrawn":
                dialog = self.prompts.pop(data["id"], None)
                if dialog:
                    dialog.destroy()
                if not self.prompts:
                    self.withdraw_notification("request")
            elif event == "received":
                self.notify_user("receive", "AirDrop · Файлы получены")
                self.airdrop_status.set_text("Получено:\n" + "\n".join(data["paths"]))
            elif event == "urls":
                self.notify_user("receive", "AirDrop · Ссылки получены")
                self.airdrop_status.set_text("Получены ссылки:\n" + "\n".join(data["urls"]))
            elif event == "failed":
                self.notify_user("receive", "AirDrop · Передача прервана")
                self.airdrop_status.set_text("Передача прервана. " + data["reason"])

    def owly_finished(self, role, process, code, error):
        if self.stopping_radio is process:
            self.stopping_radio = None
            if self.window:
                self.update_airdrop_controls()
                if self.airdrop_status.get_text() == "Завершение AirDrop…":
                    self.airdrop_status.set_text("AirDrop выключен.")
            return
        if self.processes.get(role) is not process:
            return
        del self.processes[role]
        if role in {"radio", "receive"}:
            self.stop_airdrop()
            self.airdrop_status.set_text("Сеанс AirDrop завершён.")
        if code:
            self.notify_user("error", "Ошибка AirDrop", "Подробности в приложении.")
            self.airdrop_status.set_text(f"Ошибка Owly. {error or f'Код {code}'}")
        elif role == "browse":
            self.airdrop_status.set_text("Выберите получателя." if self.receivers.get_active_id()
                                         else "Устройства AirDrop не найдены.")
        elif role == "send":
            self.notify_user("send", "AirDrop · Файлы отправлены")
            self.airdrop_status.set_text("Файлы отправлены.")
        self.update_airdrop_controls()

    def prompt_transfer(self, process, data):
        if not self.window.get_visible():
            self.window.present()
        request_id = data["id"]
        dialog = Gtk.MessageDialog(
            transient_for=self.window, message_type=Gtk.MessageType.QUESTION,
            text="Принять передачу AirDrop?",
        )
        dialog.format_secondary_text(data["sender"] + "\n" + "\n".join(data["items"]))
        dialog.add_button("Отклонить", Gtk.ResponseType.CANCEL)
        dialog.add_button("Принять", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        self.prompts[request_id] = dialog

        def respond(_, answer):
            self.prompts.pop(request_id, None)
            if not self.prompts:
                self.withdraw_notification("request")
            dialog.destroy()
            try:
                process.answer(request_id, answer == Gtk.ResponseType.ACCEPT)
            except (OSError, ValueError):
                self.airdrop_status.set_text("Сеанс передачи уже завершён.")

        dialog.connect("response", respond)
        dialog.show()

    def scan(self, _):
        self.receivers.remove_all()
        if self.start_process("browse", ["browse", "--json", "--seconds", "8"]):
            self.airdrop_status.set_text("Поиск устройств…")

    def choose_files(self):
        dialog = Gtk.FileChooserDialog(
            title="Выберите файлы", transient_for=self.window, action=Gtk.FileChooserAction.OPEN,
        )
        dialog.set_select_multiple(True)
        dialog.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Отправить", Gtk.ResponseType.ACCEPT)
        response = dialog.run()
        files = dialog.get_filenames()
        dialog.destroy()
        return files if response == Gtk.ResponseType.ACCEPT else []

    def send(self, _):
        receiver = self.receivers.get_active_id()
        files = self.pending or self.choose_files()
        if files and self.receiver_ready and receiver:
            if self.start_process("send", ["send", "--to", receiver, "--", *files]):
                self.set_pending([])
                self.airdrop_status.set_text("Отправка файлов…")

    def update_airdrop_controls(self):
        running = "radio" in self.processes
        ready = self.receiver_ready
        self.radio_button.set_sensitive(self.stopping_radio is None)
        self.radio_button.set_label("Выключить AirDrop" if running else "Включить AirDrop")
        self.folder.set_sensitive(not running and self.stopping_radio is None)
        self.scan_button.set_sensitive(ready and "browse" not in self.processes)
        self.send_button.set_sensitive(ready and bool(self.receivers.get_active_id()) and "send" not in self.processes)

    def stop_airdrop(self):
        if self.window and not self.window.get_visible() and self.receiver_ready:
            self.window.present()
        if self.keep_running.get_active():
            self.withdraw_notification('receiver')
        self.receiver_ready = False
        if self.prompts:
            self.withdraw_notification("request")
        for dialog in self.prompts.values():
            dialog.destroy()
        self.prompts.clear()
        for role in ("browse", "send", "receive", "radio"):
            process = self.processes.pop(role, None)
            if process:
                if role == "radio":
                    self.stopping_radio = process
                process.stop()
        self.receivers.remove_all()
        self.update_airdrop_controls()

    def close_window(self, _):
        self.sync.view = None
        self.stop_clip()
        self.camera.stop()
        self.stop_airdrop()
        self.pending = []
        self.window = None


if __name__ == "__main__":
    sys.argv[:] = _original_argv
    if sys.argv[1:] == ["--continuity"]:
        try:
            print(continuity.describe(*continuity.observe()))
        except (GLib.Error, OSError, RuntimeError) as error:
            sys.exit(str(error))
        sys.exit(0)
    if sys.argv[1:] in (["--phones"], ["--scan"], ["--refresh"]):
        try:
            print(json.dumps(tether.menu_phones(sys.argv[1])))
        except (GLib.Error, OSError, RuntimeError) as error:
            print(error, file=sys.stderr)
            print("[]")
        sys.exit(0)
    if sys.argv[1:] == ["--enable-icons"]:
        enable_icons()
        sys.exit(0)
    if sys.argv[1:] == ["--hotspots"]:
        for profile in wifi_profiles():
            if profile.marked:
                print(profile.uuid)
        sys.exit(0)
    if sys.argv[1:] == ["--doctor"]:
        print(diagnostics())
        sys.exit(0)
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Связь с телефоном")
    if len(sys.argv) == 3 and sys.argv[1] == "--tether":
        app = PhoneLink()
        app.register(None)
        if app.get_is_remote():
            app.activate_action("tether", GLib.Variant("s", sys.argv[2]))
            app.get_dbus_connection().flush_sync(None)
            sys.exit(0)
        app.request = sys.argv[2]
        sys.exit(app.run(sys.argv[:1]))
    if len(sys.argv) >= 5 and sys.argv[1] == "--quick" and sys.argv[3] == "--":
        app = PhoneLink()
        app.register(None)
        address = sys.argv[2]
        paths = [str(Path(p).absolute()) for p in sys.argv[4:]]
        if app.get_is_remote():
            app.open([Gio.File.new_for_path(path) for path in paths], "quick-" + address)
            app.get_dbus_connection().flush_sync(None)
            sys.exit(0)
        app.quick = (address, paths)
        sys.exit(app.run(sys.argv[:1]))
    watch = sys.argv[1:] == ["--watch"]
    sys.exit(PhoneLink(watch).run(sys.argv[:1] if watch else sys.argv))
