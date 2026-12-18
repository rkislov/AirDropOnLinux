# Instant Hotspot для ALT Linux p11

Исследование для Phone Link 0.6 от 18 декабря 2026 года. Реализация в 0.5.0 не поддерживает запуск модема через Continuity.

## Что проверяет сборка 0.6.0-alt0.1

Команда `alt-phone-link --continuity` или «Диагностика» → «Проверить Continuity за 12 секунд». Для запуска из исходников на ALT p11 с зависимостями 0.5 достаточно `python3 src/phone_link.py --continuity`. Сопряжение и изменения на iPhone не нужны.

[Прототип](../src/continuity.py) открывает отдельный сеанс [BlueZ](https://bluez.readthedocs.io/en/latest/adapter-api/) для поиска BLE. Он обрабатывает новые события, проверяя формат Tethering Source Presence по [рисунку 11 в PoPETs 2020](https://petsymposium.org/popets/2020/popets-2020-0003.pdf#page=6). Формат может измениться в новых версиях iOS. Адреса и содержимое сообщений в отчёт не попадают. Эксперимент не отправляет запросов Continuity.

Сравните два запуска при неизменных настройках телефона. В первом оставьте остальные устройства Apple в покое. Во втором, если доступен Mac с тем же Apple Account, откройте на нём список Wi-Fi в течение этих 12 секунд, без выбора телефона. Mac здесь нужен только как контрольный источник запроса. В обоих случаях отдельно зафиксируйте сигнал BLE и число профилей Wi-Fi до и после. Отсутствие сигнала не доказывает отсутствие iPhone. Сигнал также может исходить от другого устройства.

В конце проверки GTK предлагает только доступные сохранённые профили модемов, включая распознанные по имени. Проверьте имя и начало UUID, затем выберите профиль вручную. CLI не подключается. Успешное подключение к уже доступной сети проверяет только Wi-Fi. Авторизация через Apple Account и команда активации остаются открытыми задачами.

Тест `bash tests/check-continuity.sh` использует Xvfb, python3-module-dbusmock, dbus-tools и отдельные шины D-Bus. Команда подключения подменена в тесте.

## Целевой сценарий

Пользователь открывает меню сети GNOME или KDE, видит свой заблокированный iPhone и выбирает строку с кольцами. Телефон в кармане, «Разрешать другим» выключено. На нём нет профиля управления, приложения-компаньона или автоматизации. Компьютер подключается по Wi-Fi без ручного ввода пароля. Mac для работы не нужен.

Перед началом у iPhone должен быть тариф с поддержкой раздачи интернета, включены сотовые данные, Bluetooth и Wi-Fi. [Требования Apple](https://support.apple.com/en-gb/108046) и [условия подключения](https://support.apple.com/en-ie/109321).

## Где останавливается подключение

По [Apple Platform Security](https://support.apple.com/en-ge/guide/security-pdf/seca4b33e8c9/1/web/1) для устройств одной учётной записи процесс выглядит так.

| Этап | Что делает Mac | Что умеет Phone Link 0.5 |
| --- | --- | --- |
| Открытие меню | Инициирует поиск по BLE с меняющимся идентификатором, связанным с учётной записью. Совместимый iPhone сообщает о доступности модема | [phones и paired](../src/tether.py#L53) получают из BlueZ список уже сопряжённых устройств. Уровень сигнала не подтверждает доступность модема |
| Выбор телефона | Отправляет защищённый запрос на включение раздачи. Помимо шифрования BLE защищено само сообщение | [connect](../src/tether.py#L141) запрашивает обычное соединение Device1.Connect при отсутствии сохранённой сети в эфире. Без автоматизации этот вызов не даёт команды включить модем |
| Подключение | Получает параметры сети от iPhone по защищённому каналу и подключается | [available](../src/tether.py#L130) проверяет доступность заранее сохранённого профиля NetworkManager по UUID |

Семейный доступ тоже опирается на предварительно установленное доверие между устройствами. Простого входа в веб-версию iCloud для подтверждения такого доверия документация не описывает. Сопряжение BlueZ, работающий AirDrop и обнаружение BLE по отдельности не подтверждают поддержку Instant Hotspot.

## Что удалось проверить по открытым источникам

- В [evanslify/continuity](https://github.com/evanslify/continuity#current-abilities) описан анализ сообщений обнаружения. Реализация Instant Hotspot остаётся в списке задач.
- [Обзор Wi-Fi API Apple](https://developer.apple.com/documentation/technotes/tn3111-ios-wifi-api-overview) не даёт Linux-клиенту интерфейса для удалённого запуска Personal Hotspot.
- [Команда PersonalHotspot](https://developer.apple.com/documentation/devicemanagement/settingscommand/command-data.dictionary/settings-data.dictionary/personalhotspot-data.dictionary) относится к управлению устройствами. Этот вариант исключён условиями проекта.

В проверенных источниках нет воспроизводимого способа зарегистрировать Linux-клиент как доверенное устройство для Instant Hotspot и получить ответ iPhone. Это ограничение текущего исследования. Переработка меню или увеличение времени сканирования его не устранят.

## Авторизация Apple Account и заблокированный iPhone

Проверка 18 декабря 2026 года. [Публичные метаданные Apple](https://appleid.apple.com/.well-known/openid-configuration) перечисляют `openid`, `email` и `name`. [Sign in with Apple](https://developer.apple.com/documentation/signinwithapple/receiving-a-users-identity-token) подтверждает личность пользователя для приложения. В опубликованных разрешениях нет регистрации устройства для Continuity или права запросить включение модема. Добавление формы входа в Phone Link не решает эту задачу.

[Wi-Fi Infrastructure](https://developer.apple.com/documentation/WiFiInfrastructure) позволяет приложению на iPhone делиться данными Wi-Fi с сопряжённым аксессуаром. Это требует приложения и сопряжения. В документации нет команды удалённой активации Personal Hotspot.

### Воспроизведение проверки

Из корня проекта выполните `python3 research/check_apple_support.py` для получения публичных метаданных. На Mac с Xcode добавьте `--xcode`. [Скрипт](../research/check_apple_support.py) не входит в RPM, не запрашивает данные учётной записи и не подключается к телефону. Он ищет упоминания Instant Hotspot и Personal Hotspot в заголовках и Swift-интерфейсах общедоступных фреймворков. Ошибки чтения выводятся отдельно.

| SDK | Проверено файлов | Результат |
| --- | ---: | --- |
| macOS 27.3 | 6986 | В CWNetworkProfile.h строка 74 содержит поле _isPersonalHotspot в секции @private. Метода включения нет |
| iPhoneOS 27.3 | 4523 | Совпадений нет |

Поиск по названиям не исключает API с другой терминологией. Для реализации нужен документированный способ авторизовать клиент на ALT, затем запросить раздачу с разрешения владельца при заблокированном экране. Пока такого способа не найдено. Результаты входа в приложение, обнаружение телефона в эфире и доступность Wi-Fi не доказывают, что iPhone принял команду.

## Как проверить будущую реализацию

1. Контрольный опыт на совместимом Mac с тем же Apple Account. При выключенном «Разрешать другим» и заблокированном iPhone выбрать телефон из меню Wi-Fi. Проверить доступ в интернет. Если контроль не проходит, результат на Linux будет неоднозначен.
2. Отключить Mac от точки доступа и выключить его. Дождаться исчезновения сети. На тестовом ALT убедиться, что нет сохранённого Wi-Fi-профиля телефона, других маршрутов в интернет, USB и активного Bluetooth PAN.
3. Открыть меню сети. До клика не должно возникать подключения. После клика проверить, что активный интерфейс именно Wi-Fi, маршрут наружу проходит через него и открывается внешняя HTTPS-страница. Зафиксировать время и необходимость действий на телефоне.
4. Повторить после разрыва связи и блокировки экрана в GNOME и KDE. Проверить отказ при недоступном телефоне. Не подменять ошибку переключением на PAN.
5. В отчёте указать версии iOS, ALT, BlueZ, NetworkManager и оболочки, модель адаптера, результат каждого этапа. Не публиковать данные учётной записи, пароли и идентификаторы устройств.

## Черновик запроса в Apple

[Форма для участников Apple Developer Program](https://developer.apple.com/support/interoperability-requests) и [отдельный порядок для ЕС](https://developer.apple.com/support/ios-interoperability/). Запрос не отправлен.

> **Instant Hotspot interoperability for a Linux desktop**
>
> Phone Link is an open-source network menu integration for GNOME and KDE on ALT Linux. We want users to select their own nearby, locked iPhone and connect over Wi-Fi while Allow Others to Join is off. The Linux computer may initially be offline. We want to preserve Apple's device authorization, privacy and revocation controls without requiring an iOS app, management profile, Shortcuts automation or a Mac relay.
>
> Is there a supported way for a Linux desktop to establish user-authorized device trust for Instant Hotspot, discover an eligible iPhone and request activation? If available, please share the enrollment requirements, client API or protocol specification, test environment and distribution terms for an open-source Linux client. If unavailable, please consider providing this interoperability.
