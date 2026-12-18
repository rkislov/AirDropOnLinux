import os
from pathlib import Path
import importlib.util
import subprocess

from gi.repository import Gio, GLib

from network import wifi_profiles
from tether import phones

EXTENSION = "phone-link@altlinux.ru"


def enable_icons():
    schema = Gio.SettingsSchemaSource.get_default().lookup("org.gnome.shell", True)
    if not schema:
        return
    shell = Gio.Settings.new_full(schema, None, None)
    # Respect per-user opt-outs and the global extension switch.
    if EXTENSION in shell.get_strv("disabled-extensions"):
        return
    enabled = shell.get_strv("enabled-extensions")
    if EXTENSION not in enabled and shell.is_writable("enabled-extensions"):
        shell.set_strv("enabled-extensions", [*enabled, EXTENSION])
        Gio.Settings.sync()


def diagnostics():
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "не определено")
    lines = [f"Окружение — {desktop}"]
    if "GNOME" in desktop:
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            info, = bus.call_sync(
                "org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions",
                "org.gnome.Shell.Extensions", "GetExtensionInfo",
                GLib.Variant("(s)", (EXTENSION,)), None, Gio.DBusCallFlags.NONE, 3000, None,
            ).unpack()
            lines.append("Расширение GNOME активно" if info.get("state") == 1
                         else "Проверьте Phone Link в расширениях GNOME и перезайдите в сеанс.")
        except GLib.Error as error:
            lines.append(f"GNOME Shell — {error.message}")
    if "KDE" in desktop:
        installed = Path("/usr/share/plasma/plasmoids/ru.altlinux.phonelink/metadata.json").exists()
        lines.append("Модуль Plasma установлен" if installed else "Модуль Plasma отсутствует")
    try:
        profiles = wifi_profiles()
        lines.append(f"Профилей Wi-Fi — {len(profiles)}, отмечено — {sum(p.marked for p in profiles)}")
    except (RuntimeError, GLib.Error) as error:
        lines.append(f"NetworkManager — {error}")
    try:
        lines.append(f"Сопряжённых телефонов Bluetooth на включённых адаптерах — {len(phones())}")
    except (OSError, RuntimeError, GLib.Error) as error:
        lines.append(f"Bluetooth — {error}")
    lines.append("Android · PyBluez доступен" if importlib.util.find_spec("bluetooth") else "Android · системный BlueZ SDP")
    try:
        result = subprocess.run(["owly", "doctor"], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=15)
        lines.append("AirDrop\n" + result.stdout.strip())
    except FileNotFoundError:
        lines.append("Для AirDrop нужен Owly. В переносимой сборке он не установлен.")
    except (OSError, subprocess.SubprocessError) as error:
        lines.append(f"Owly — {error}")
    return "\n\n".join(lines)
