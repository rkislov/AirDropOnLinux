# Проверка Phone Link в Wayland на ALT p11

Тест запускает GNOME Shell или KWin в окне Xvfb. Приложение подключается к Wayland. Xvfb нужен для воспроизводимых кликов и снимков экрана. Временный домашний каталог и две отдельные шины D-Bus изолируют настройки и тестовый NetworkManager.

В одноразовом контейнере ALT p11 с подключённым репозиторием p11 установите RPM из выпуска и пакеты для теста. Команды приведены для корня репозитория.

```sh
apt-get update
apt-get install -y ./dist/alt-phone-link-0.7.0-alt0.1.$(uname -m).rpm \
    xvfb-run xorg-xvfb dbus-tools fonts-ttf-dejavu plasma-workspace \
    plasma-desktop plasma-nm gnome-shell xdotool python3-module-dbusmock
```

Запускайте проверки по очереди от обычного пользователя. Используйте контейнер без сети и без подключённых устройств. В минимальном контейнере без logind пустой каталог `/run/systemd/seats` может помешать запуску GNOME. Удалите этот пустой каталог командой `rmdir /run/systemd/seats` только внутри одноразового контейнера без logind.

```sh
LANG=C.UTF-8 bash tests/wayland/run.sh GNOME
LANG=C.UTF-8 bash tests/wayland/run.sh KDE
```

Сценарий проверяет тип дисплея GTK, число помеченных профилей. В KDE он размещает штатный системный лоток на временном рабочем столе. Тестовые сети создаёт python-dbusmock. Сначала iPhone и Pixel распознаются по имени Wi-Fi без ручных меток. Затем для Pixel через D-Bus задаётся исключение с ключом `org.altlinux.phone-link.hotspot=no`.

В начале вывода указан каталог со снимками `marked.png` и `unmarked.png`. Сравнение областей значков проверяет, что после повторного открытия меню изменился только значок Pixel. Форму колец проверьте визуально. Координаты рассчитаны на GNOME Shell 48.5 и Plasma 6.7.6 со стандартным масштабом, английским интерфейсом и шрифтом DejaVu.

Для отдельной проверки Bluetooth выполните

```sh
BLUETOOTH_TEST=1 LANG=C.UTF-8 bash tests/wayland/run.sh GNOME
BLUETOOTH_TEST=1 LANG=C.UTF-8 bash tests/wayland/run.sh KDE
```

В этом режиме BlueZ имитирует два сопряжённых телефона и один посторонний. Сценарий сохраняет снимок `phones.png`, проверяет отсутствие самопроизвольных команд и нажимает строку Pixel. Тестовая замена nmcli фиксирует создание PAN и активацию профиля. Проверка не передаёт файлы и не проверяет радиосвязь, AWDL или доступ в интернет. В контейнере ожидаемы сообщения об отсутствии Bluetooth и некоторых служб рабочего стола.
