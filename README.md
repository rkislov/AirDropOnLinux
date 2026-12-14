# Связь с телефоном

GTK-приложение для ALT p11. В одном окне доступны режим модема iPhone и Android, AirDrop и запуск Android Quick Share через Packet.

| Возможность | iPhone | Android |
| --- | --- | --- |
| Интернет по Wi‑Fi | Сохранённая сеть NetworkManager | Сохранённая сеть NetworkManager |
| Интернет по USB | `ipheth` после доверия к компьютеру | USB-модем RNDIS, NCM или USB Ethernet |
| Обмен файлами | AirDrop через Owly, приём и отправка | Quick Share через Packet, приём и отправка |

## Скриншоты

GTK-приложение с демонстрационными устройствами.

| Режим модема | AirDrop | Quick Share |
| --- | --- | --- |
| [![Настройка профиля режима модема](docs/screenshots/hotspot.png)](docs/screenshots/hotspot.png) | [![Выбор получателя AirDrop](docs/screenshots/airdrop.png)](docs/screenshots/airdrop.png) | [![Вкладка Quick Share для Android](docs/screenshots/quick-share.png)](docs/screenshots/quick-share.png) |

## Установка на ALT p11

[Скачать RPM приложения и исходные RPM для GNOME и KDE](https://github.com/rkislov/AirDropOnLinux/releases/latest).

Установите RPM приложения командой `sudo apt-get install ./alt-phone-link-0.1.0-alt1.noarch.rpm`. Для запуска из исходников установите `python3-module-pygobject3`, `libgtk+3-gir`, `libnm-gir` и `NetworkManager-daemon`, затем выполните `python3 src/phone_link.py`. Приложение запускается от пользователя в графическом сеансе с NetworkManager.

### Режим модема в GNOME и KDE Plasma

1. Включите точку доступа на iPhone или Android и один раз сохраните её Wi‑Fi-сеть через штатное меню сети.
2. Во вкладке «Режим модема» выберите сохранённый профиль и отметьте его. Приложение записывает `org.altlinux.phone-link.hotspot=yes` в `user.data` профиля NetworkManager.
3. Когда телефон снова раздаёт Wi‑Fi, выберите его сеть в штатном меню. С патчем соответствующая строка отображается со значком из двух сцепленных колец. <img src="data/icons/phone-hotspot-symbolic.svg" width="16" height="16" alt="Два сцепленных кольца">

NetworkManager хранит отметку, а значок выбирает интерфейс рабочего стола. Для ALT p11 собраны исходные пакеты с включённым патчем значка:

- GNOME Shell 48.5 — `gnome-shell-48.5-alt2.phonelink1.src.rpm`. [Патч GNOME Shell](packaging/p11/gnome-shell-48.5.patch)
- KDE Plasma NM 6.7.5 — `plasma-nm-6.7.5-alt1.phonelink1.src.rpm`. [Патч Plasma NM](packaging/p11/plasma-nm-6.7.5.patch)

Соберите нужный SRC.RPM под архитектуру целевой машины в окружении p11, например через `hsh <каталог-hasher> <путь-к-src.rpm>` с настроенными репозиториями p11. Установите полученные пакеты для своего рабочего стола вместе с `alt-phone-link`, который доставляет значок, и перезапустите графический сеанс. Для переноса на другую версию проверьте соответствующий патч с `patch -p1 --dry-run` в её дереве исходников.

Включение точки доступа при заблокированном iPhone остаётся задачей Instant Hotspot. Строка Wi‑Fi появляется, когда сеть телефона обнаружена. USB-модем отображается в штатном меню как проводное подключение. Для iPhone по USB нужны `usbmuxd`, `libimobiledevice`, модуль ядра `ipheth` и кабель передачи данных. При первом подключении разблокируйте iPhone, подтвердите доверие и при необходимости выполните `idevicepair pair`. На Android включите «USB-модем» после подключения кабеля.

### AirDrop

Нужен Owly с [JSON-интерфейсом](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/docs/cli-json.md). Он добавлен после релиза 0.5.0. Для воспроизводимой сборки на Linux используйте коммит `b611c3024924cf9fa20a048dfeaaafd3ce1e39c2` или более новую версию с этим интерфейсом:

```sh
git clone https://github.com/t4t5/owly.git
cd owly
git checkout b611c3024924cf9fa20a048dfeaaafd3ce1e39c2
cargo build --release --locked -p owlyd -p owly-cli
sudo packaging/install.sh owly
sudo systemctl daemon-reload
sudo nmcli general reload conf
owly doctor
```

Сборка Owly требует Rust 1.88 или новее. Возможность передачи зависит от карты, драйвера и ядра. При работе AirDrop в эксклюзивном режиме используйте USB для доступа в интернет. В приложении выберите папку и включите AirDrop. Входящая передача потребует подтверждения. Для отправки включите видимость AirDrop на iPhone, запустите поиск и выберите файлы.

### Quick Share

Установите [Packet из Flathub](https://flathub.org/apps/io.github.nozwock.Packet):

```sh
flatpak install flathub io.github.nozwock.Packet
```

Держите Bluetooth включённым и подключите компьютер и Android к одной Wi‑Fi-сети. На вкладке Quick Share можно выбрать файлы и передать их в окно отправки Packet через интерфейс D-Bus. Входящие запросы подтверждаются в Packet. Для версии из Flatpak приложение выдаёт Packet временный доступ на чтение выбранных файлов через портал документов.

## Сборка RPM

Из каталога исходников на ALT p11:

```sh
sudo apt-get install rpm-build rpm-build-python3 make
topdir="$(mktemp -d)"
mkdir -p "$topdir/SOURCES"
tar --transform='s,^,alt-phone-link-0.1.0/,' \
    --exclude=__pycache__ -czf "$topdir/SOURCES/alt-phone-link-0.1.0.tar.gz" \
    Makefile README.md LICENSE src data packaging
rpmbuild --define "_topdir $topdir" -ba alt-phone-link.spec
ls "$topdir/RPMS/noarch/"
```
