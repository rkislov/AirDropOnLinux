#!/usr/bin/python3
from pathlib import Path
import subprocess
import sys
from threading import Thread

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango

from airdrop import OwlyProcess
from integration import diagnostics, enable_icons
from network import NearbyPhones, tag_hotspot, wifi_profiles
from sharing import local_files, send_to_packet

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
        except (OSError, RuntimeError, subprocess.SubprocessError, GLib.Error) as error:
            GLib.idle_add(callback, None, str(error))
        else:
            GLib.idle_add(callback, result, None)
        finally:
            context.pop_thread_default()

    Thread(target=run, daemon=True).start()


class PhoneLink(Gtk.Application):
    def __init__(self, watch=False):
        flags = Gio.ApplicationFlags.HANDLES_OPEN
        if watch:
            flags |= Gio.ApplicationFlags.IS_SERVICE
        super().__init__(application_id=APP_ID, flags=flags)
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
        if self.watch:
            self.hold()
        show = Gio.SimpleAction.new("show", None)
        show.connect("activate", lambda *_: self.activate())
        self.add_action(show)
        try:
            self.monitor = NearbyPhones(self.nearby_changed)
        except GLib.Error as error:
            print(error, file=sys.stderr)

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
        dialog.add_button("AirDrop", 1)
        dialog.add_button("Quick Share", 2)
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
                self.share_packet(paths)

        dialog.connect("response", selected)
        dialog.show()

    def set_pending(self, paths):
        self.pending = paths
        self.pending_label.set_text("Выбрано файлов: " + str(len(paths)) + " · " +
                                    ", ".join(Path(path).name for path in paths[:3]))
        self.pending_row.set_visible(bool(paths))
        self.send_button.set_label("Отправить" if paths else "Выбрать файлы…")

    def do_activate(self):
        if self.window is None:
            self.build_window()
        self.refresh_network()
        self.window.present()

    def build_window(self):
        self.window = Gtk.ApplicationWindow(application=self, title="Связь с телефоном")
        self.window.set_default_size(620, 420)
        self.window.connect("destroy", self.close_window)
        self.window.connect("delete-event", self.hide_receiver)
        header = Gtk.HeaderBar(title="Связь с телефоном", show_close_button=True)
        self.window.set_titlebar(header)

        self.tabs = tabs = Gtk.Notebook()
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
        internet.pack_start(label("После установки пакета заново войдите в сеанс GNOME или KDE. Режим модема включается на телефоне."), False, False, 0)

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

        android = self.page(tabs, "Quick Share")
        android.pack_start(label("Откройте Packet на компьютере и Quick Share на Android. Включите Bluetooth и подключите оба устройства к одной Wi‑Fi-сети."), False, False, 0)
        quick_controls = Gtk.Box(spacing=8)
        quick_controls.pack_start(button("Открыть Packet для приёма", self.open_packet), False, False, 0)
        quick_controls.pack_start(button("Отправить файлы…", self.send_packet), False, False, 0)
        android.pack_start(quick_controls, False, False, 0)
        self.packet_status = label()
        android.pack_start(self.packet_status, False, False, 0)

        checks = self.page(tabs, "Диагностика")
        self.check_button = button("Проверить систему", self.check_system)
        self.report = label("Проверка покажет состояние NetworkManager, Packet и отчёт owly doctor.")
        self.report.set_selectable(True)
        checks.pack_start(self.check_button, False, False, 0)
        checks.pack_start(self.report, False, False, 0)
        self.update_network_controls()
        self.window.show_all()
        self.set_pending([])

    def check_system(self, _):
        self.check_button.set_sensitive(False)
        self.report.set_text("Проверяем систему…")

        def finished(report, error):
            if self.window:
                self.check_button.set_sensitive(True)
                self.report.set_text(error or report)

        background(diagnostics, finished)

    def hide_receiver(self, *_):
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

    def open_packet(self, _):
        try:
            Gio.Subprocess.new(["packet"], Gio.SubprocessFlags.NONE)
            self.packet_status.set_text("")
        except GLib.Error as error:
            self.packet_status.set_text(str(error))

    def send_packet(self, _):
        files = self.choose_files()
        if not files:
            return

        self.share_packet(files)

    def share_packet(self, files):
        self.packet_status.set_text("Открываем Packet…")
        self.hold()

        def finished(_, error):
            message = (f"Не удалось передать файлы в Packet. {error}" if error
                       else "Выберите получателя в окне Packet.")
            if self.window:
                self.packet_status.set_text(message)
            self.notify_user("packet", "Ошибка Quick Share" if error else "Quick Share", message)
            self.release()

        background(lambda: send_to_packet(files), finished)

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
        self.stop_airdrop()
        self.pending = []
        self.window = None


if __name__ == "__main__":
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
    watch = sys.argv[1:] == ["--watch"]
    sys.exit(PhoneLink(watch).run(sys.argv[:1] if watch else sys.argv))
