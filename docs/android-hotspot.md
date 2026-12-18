# Интернет с заблокированного Android в ALT Linux

Цель — после однократного сопряжения нажать строку с кольцами в меню сети GNOME или KDE. На телефоне выключены оба режима раздачи, Bluetooth включён, мобильный интернет доступен. Проверяем отдельно обычную блокировку и холодную загрузку до первого ввода PIN. Исключаем root, Shizuku, отладку и сценарии автоматизации.

## Кто может включить системную точку доступа

В [TetheringService Android 17](https://android.googlesource.com/platform/packages/modules/Connectivity/+/refs/heads/android17-release/Tethering/src/com/android/networkstack/tethering/TetheringService.java) важны три метода — startTethering, isRequestAllowedForDOOrCarrierApp и hasTetherChangePermission.

При включённой поддержке конфигурации Soft AP служба принимает обычный запрос с системным правом TETHER_PRIVILEGED. Есть исключение для приложения с правами оператора или владельца полностью управляемого устройства (Device Owner). Для него нужен запрос Wi-Fi с явной [SoftApConfiguration](https://developer.android.com/reference/android/net/TetheringManager.TetheringRequest.Builder). Одного WRITE_SETTINGS в этой ветке недостаточно.

[Receiver.java](../android/src/Receiver.java) в alt0.5 отправляет запрос без явной конфигурации. Добавление конфигурации само по себе прав не даёт. [Полное управление устройством](https://source.android.com/docs/devices/admin) штатно оформляют при первоначальной настройке корпоративного телефона. Обычная установка APK на личный телефон или рабочий профиль такого статуса не дают. Сбрасывать личный телефон ради эксперимента не рекомендуем.

## Готовые механизмы

| Механизм | Что требуется на принимающей стороне |
| --- | --- |
| [Google Instant Hotspot](https://support.google.com/android/answer/14993633?hl=en) | Совместимое Android-устройство с тем же аккаунтом Google |
| [Chromebook Instant Tethering](https://support.google.com/chromebook/answer/7457148) | Поддерживаемый Chromebook, общий аккаунт Google и привязка телефона в ChromeOS |
| [Samsung Auto Hotspot](https://www.samsung.com/us/mobile/connected-experience/) | В описанном сценарии используется Galaxy Tab с тем же Samsung Account |
| [Xiaomi Network Sync](https://www.mi.com/in/item/3224100721) | Совместимый планшет Xiaomi с включённым взаимодействием устройств |
| [Microsoft Instant Hotspot](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/instant-hotspot) | Windows 11 и совместимый телефон с Link to Windows |
| [Bluetooth PAN](https://support.google.com/android/answer/9059108?hl=ru) | ALT может подключиться, когда на телефоне уже включён Bluetooth-модем |

В этих инструкциях нет поддерживаемого способа зарегистрировать ALT как клиент удалённого запуска с нуля. Гарантий работы с ALT до первого ввода PIN они также не дают.

## План проверок для личных телефонов

Если нужен интернет на самом ПК, можно проверить передачу данных через [BluetoothSocket](https://developer.android.com/reference/android/bluetooth/BluetoothSocket). Системная точка останется выключенной. [LocalOnlyHotspot](https://developer.android.com/develop/connectivity/wifi/localonlyhotspot) сам по себе также не даёт выхода в интернет.

1. Сохранить выбор доверенного ПК и запуск службы через Direct Boot. Проверить подключение по защищённому RFCOMM именно с этого ПК после перезагрузки. Запрос от второго сопряжённого ПК должен отклоняться.
2. По явному нажатию в меню сети выполнить пробную загрузку небольшого файла по HTTPS через мобильную сеть телефона. Проверять TLS на компьютере. Отключить остальные подключения ПК и Wi-Fi телефона, сверить контрольную сумму и расход мобильного трафика.
3. Повторить на Samsung, Xiaomi и Pixel после обычной блокировки и после перезагрузки до первого PIN. Отдельно записать доступность SIM, запуск службы, установку канала, скорость и восстановление после потери связи.
4. Только после проверки канала оценить системное подключение в ALT с маршрутизацией и DNS. Проверить отключение из меню, отзыв доверия и восстановление маршрутов при обрыве. Одна успешная загрузка ещё не подтверждает работу всех программ.

В [0.6.1](../android/README.md) добавлен экспериментальный SOCKS5 и переход на локальную сеть Wi-Fi. В alt0.5 реализован только обмен командами. [Проверка на эмуляторе](../android/README.md) подтвердила запуск слушателя до PIN. Передача интернет-трафика и работа на физических телефонах остаются непроверенными.
