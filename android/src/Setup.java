package ru.altlinux.phonewake;

import android.app.Activity;
import android.bluetooth.*;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.*;
import android.widget.*;

public class Setup extends Activity {
    private LinearLayout root, panel;
    private ScrollView scroll;
    private boolean hero, dark, pairing;
    private int ink, accent, surface;
    private String progress, pickerPeer;
    private boolean requested;

    private String[] missingPermissions() {
        return PermissionPlan.missing(Build.VERSION.SDK_INT,
                permission -> checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED);
    }

    private void ask(String[] permissions) {
        requested = true;
        Boot.settings(this).edit().putBoolean("askedFileWifi72", true).apply();
        requestPermissions(permissions, 1);
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == 2) {
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) scan();
            else toast("Нет доступа к камере. Можно выбрать ПК вручную.");
        }
        if (code == 1) {
            requested = false;
            if (Boot.permitted(this) && Boot.selected(this) != null) Boot.restore(this);
            render();
        }
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private android.graphics.drawable.GradientDrawable rounded(int fill, int radius) {
        android.graphics.drawable.GradientDrawable bg = new android.graphics.drawable.GradientDrawable();
        bg.setColor(fill);
        bg.setCornerRadius(dp(radius));
        return bg;
    }

    private void card(String name, boolean top) {
        hero = top;
        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackground(rounded(top ? 0xff103653 : surface, 22));
        panel.setPadding(dp(20), dp(15), dp(20), dp(20));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = dp(14);
        root.addView(panel, params);
        if (top) {
            TextView mark = text("С В Я З К А     /     0.10.0", 13);
            mark.setTextColor(0xff79efd2);
            mark.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        }
        text(name, top ? 28 : 21).setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
    }

    private TextView text(String value, int size) {
        TextView t = new TextView(this);
        t.setText(value);
        t.setTextSize(size);
        t.setTextColor(hero ? Color.WHITE : ink);
        t.setPadding(0, dp(5), 0, dp(5));
        t.setLineSpacing(dp(2), 1f);
        panel.addView(t);
        return t;
    }

    private void button(String value, Runnable action) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setText(value);
        b.setTextSize(16);
        b.setBackground(new android.graphics.drawable.RippleDrawable(
                android.content.res.ColorStateList.valueOf(0x33099088),
                rounded(hero ? 0xff78eed1 : (dark ? 0xff163d45 : 0xffe1f4ef), 14), null));
        b.setTextColor(hero ? 0xff07384a : accent);
        b.setPadding(dp(12), dp(10), dp(12), dp(10));
        b.setStateListAnimator(null);
        b.setMinHeight(dp(48));
        b.setOnClickListener(v -> action.run());
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(9);
        panel.addView(b, params);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (state != null) pickerPeer = state.getString("pickerPeer");
        dark = (getResources().getConfiguration().uiMode & 48) == 32;
        ink = dark ? 0xffe2eff7 : 0xff18364b;
        accent = dark ? 0xff7be9ce : 0xff086154;
        surface = dark ? 0xff142b3c : Color.WHITE;
        scroll = new ScrollView(this);
        scroll.setBackgroundColor(dark ? 0xff091d2d : 0xffedf3f7);
        scroll.setFitsSystemWindows(true);
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int margin = dp(16);
        root.setPadding(margin, margin, margin, margin);
        scroll.addView(root);
        setContentView(scroll);
        int light = android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                | android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
        getWindow().getInsetsController().setSystemBarsAppearance(dark ? 0 : light, light);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putString("pickerPeer", pickerPeer);
        super.onSaveInstanceState(state);
    }

    @Override protected void onResume() {
        super.onResume();
        // An update can leave the background service stopped until the app is visible.
        if (!Receiver.running && Boot.permitted(this) && Boot.selected(this) != null)
            Boot.restore(this);
        render();
        if (!requested && !Boot.settings(this).getBoolean("askedFileWifi72", false)) {
            String[] missing = missingPermissions();
            if (missing.length > 0) ask(missing);
            else Boot.settings(this).edit().putBoolean("askedFileWifi72", true).apply();
        }
    }

    private void toast(String msg) { Toast.makeText(this, msg, Toast.LENGTH_LONG).show(); }

    private void scan() {
        if (checkSelfPermission(android.Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{android.Manifest.permission.CAMERA}, 2);
        else startActivityForResult(new Intent(this, Scan.class), 3);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 4) {
            if (result == RESULT_OK && data != null) {
                try { Library.add(this, pickerPeer, data.getData()); }
                catch (java.io.IOException e) { toast(e.getMessage()); }
                catch (RuntimeException e) { toast("Нет доступа к папке. Выберите локальный каталог заново."); }
            }
            pickerPeer = null;
            render();
            return;
        }
        if (request != 3 || result != RESULT_OK || data == null || pairing) return;
        String qr = data.getStringExtra("qr");
        if (qr == null || !qr.matches("SVZ1[|](?:[0-9A-F]{2}:){5}[0-9A-F]{2}[|][0-9a-f]{32}")) {
            toast("Нужен QR-код из приложения «Связка» на Linux.");
            return;
        }
        String peer = qr.substring(5, 22);
        confirm(peer, () -> {
            pairing = true;
            progress = "Подтвердите сопряжение Bluetooth и запрос в окне «Связки» на ПК.";
            render();
            new Thread(() -> {
                try {
                    Control.pair(this, peer, qr.substring(23));
                    runOnUiThread(() -> {
                        if (isDestroyed() || isFinishing()) return;
                        pairing = false;
                        progress = null;
                        select(peer);
                    });
                } catch (Exception e) {
                    runOnUiThread(() -> {
                        if (isDestroyed() || isFinishing()) return;
                        pairing = false;
                        progress = "Связь не установлена. Проверьте Bluetooth и получите новый код на ПК.";
                        render();
                    });
                }
            }).start();
        });
    }

    private void confirm(String address, Runnable action) {
        new android.app.AlertDialog.Builder(this).setTitle("Доверять компьютеру?")
                .setMessage(address + "\nСверьте адрес ПК. Приём запросов автоматически запускается после перезагрузки. При смене ПК все его разрешения нужно выдать заново.")
                .setNegativeButton("Отмена", null).setPositiveButton("Подключить", (d, w) -> action.run()).show();
    }

    private void select(String peer) {
        if (peer == null || !peer.equals(Boot.selected(this))) {
            ClipProvider.clear();
            Library.remove(this, null);
            Boot.settings(this).edit().remove("mutedApps").remove("autoFiles").remove("clipboard").remove("images").remove("internet")
                    .remove("wifi").remove("notify").remove("detail").remove("ring").putString("peer", peer).apply();
            FindPhone.stop(this);
            stopService(new Intent(this, Receiver.class));
        }
        if (peer != null && !Boot.restore(this)) toast("Не удалось запустить приём. Проверьте разрешения.");
        progress = null;
        render();
        scroll.scrollTo(0, 0);
    }

    private CheckBox option(String title, boolean on) {
        CheckBox box = new CheckBox(this);
        box.setText(title);
        box.setTextColor(ink);
        box.setTextSize(16);
        box.setButtonTintList(android.content.res.ColorStateList.valueOf(accent));
        box.setPadding(dp(7), dp(7), 0, dp(7));
        box.setMinHeight(dp(48));
        box.setChecked(on);
        panel.addView(box);
        return box;
    }

    private boolean enabled(String key, String peer) {
        return peer.equals(Boot.settings(this).getString(key, null));
    }

    private void access(String key, String title, String peer) {
        option(title, enabled(key, peer)).setOnCheckedChangeListener((box, on) -> {
            if (!peer.equals(Boot.selected(this))) return;
            android.content.SharedPreferences.Editor edit = Boot.settings(this).edit().putString(key, on ? peer : null);
            if (!on && key.equals("images")) ClipProvider.clear();
            if (!on && key.equals("notify")) edit.remove("detail");
            if (!on && key.equals("internet")) edit.remove("wifi");
            edit.apply();
            if (!on && key.equals("internet")) Boot.restore(this);
            if (!on && key.equals("ring")) FindPhone.stop(this);
            if (key.equals("notify") || key.equals("internet")) render();
        });
    }

    private void render() {
        root.removeAllViews();
        String saved = Boot.selected(this);
        boolean ready = Boot.permitted(this);
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        boolean bluetooth = ready && adapter != null && adapter.isEnabled();
        String name = saved == null || !bluetooth ? null : adapter.getRemoteDevice(saved).getName();
        card(saved == null ? "Телефон и Linux" : (name == null ? "Мой компьютер" : name), true);
        if (saved != null) {
            text(saved + "   ·   Автозапуск", 15);
            if (bluetooth && adapter.getRemoteDevice(saved).getBondState() != BluetoothDevice.BOND_BONDED)
                text("Сопряжение потеряно. Повторите подключение по QR-коду.", 15);
        }
        if (progress != null) text(progress, 16);
        if (pairing) return;
        if (!ready) text("Для связи нужны Bluetooth и уведомления о входящих запросах.", 16);
        else if (!bluetooth) {
            text("Включите Bluetooth для связи с компьютером.", 16);
            button("Настройки Bluetooth", () -> startActivity(new Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS)));
        } else if (saved == null) {
            text("На компьютере откройте «Связку» и выберите «Показать QR-код» во вкладке Android.", 16);
            button("Сканировать QR-код", this::scan);
        } else {
            button("Отправить файлы на ПК", () -> startActivity(new Intent(this, Share.class)));
            button("Отправить папку", () -> startActivity(new Intent(this, Share.class).setAction("folder")));
        }
        String[] missing = missingPermissions();
        boolean canHost = checkSelfPermission(FileHotspot.permission()) == PackageManager.PERMISSION_GRANTED;
        if (missing.length > 0) {
            card("Разрешения Android", false);
            if (!canHost) text(Build.VERSION.SDK_INT >= 33 ? "Для временной сети нужен доступ к устройствам поблизости."
                    : "Для временной сети Android 12 требует доступ к точному местоположению.", 15);
            button("Запросить разрешения", () -> ask(missing));
            button("Настройки приложения", () -> startActivity(new Intent(
                    android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    android.net.Uri.parse("package:" + getPackageName()))));
        }
        if (saved != null) {
            card("Мои папки на ПК", false);
            text("Выбранный ПК сможет читать файлы и вложенные папки, включая новые снимки, даже при заблокированном экране после первого ввода PIN. Удалять оригиналы с ПК нельзя.", 15);
            for (String tree : Library.roots(this, saved)) {
                String folder = Library.label(android.net.Uri.parse(tree));
                button("Закрыть доступ · " + folder, () -> {
                    Library.remove(this, tree);
                    render();
                    toast("Доступ закрыт. Ранее сделанные копии останутся на ПК.");
                });
            }
            button("Открыть папку для ПК", () -> {
                pickerPeer = saved;
                startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION |
                                Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION), 4);
            });
            text("Для галереи выберите DCIM или Camera. На ПК откройте «Мой телефон» и нажмите «Обновить».", 15);
            card("Найти телефон", false);
            access("ring", "Разрешить звуковой сигнал с ПК", saved);
            text("Мелодия звонка прозвучит до 25 секунд с текущей громкостью. Остановить её можно в уведомлении.", 15);
            button("Остановить звук", () -> FindPhone.stop(this));
            card("Уведомления на ПК", false);
            text("Передавать по Bluetooth названия приложений при разблокированном экране. Разрешите показ также на ПК.", 15);
            access("notify", "Показывать на этом компьютере", saved);
            if (enabled("notify", saved)) {
                if (!Mirror.granted(this)) text("Для чтения уведомлений включите системный доступ «Связки».", 15);
                button("Выбрать приложения из недавних", () -> Mirror.filters(this, saved));
                access("detail", "Добавлять текст публичных уведомлений", saved);
                text("Текст может содержать личные данные и остаться в истории уведомлений ПК.", 14);
            }
            if (enabled("notify", saved) || Mirror.granted(this))
                button("Доступ к уведомлениям Android", () -> startActivity(new Intent(
                        android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
            card("Веб-камера", false);
            text("Видео без звука для выбранного ПК. Держите экран открытым.", 15);
            button("Открыть камеру", () -> startActivity(new Intent(this, Webcam.class)));
            card("Файлы и буфер обмена", false);
            access("autoFiles", "Принимать файлы без подтверждения", saved);
            access("clipboard", "Разрешить обмен текстом буфера", saved);
            access("images", "Обмен картинками буфера до 4 МиБ", saved);
            text("Для ссылки или заметки выберите «Поделиться» → «Связка» → «Продолжить на ПК».", 15);
            button("Синхронизация буфера", () -> {
                if (enabled("clipboard", saved) || enabled("images", saved)) startActivity(new Intent(this, TextSync.class));
                else toast("Сначала разрешите обмен текстом или картинками.");
            });
        }
        if (bluetooth) {
            card(saved == null ? "Подключить вручную" : "Управление подключением", false);
            if (saved != null) button("Сканировать QR-код", this::scan);
            text("Выберите сопряжённый компьютер. Приём запросов будет запускаться автоматически.", 15);
            for (BluetoothDevice device : adapter.getBondedDevices()) {
                String address = device.getAddress();
                if (!address.equals(saved)) button((device.getName() == null ? "Bluetooth" : device.getName()) +
                        "\n" + address, () -> confirm(address, () -> select(address)));
            }
            button("Сопряжение Bluetooth", () -> startActivity(new Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS)));
        }
        if (saved != null) {
            if (!bluetooth) card("Управление подключением", false);
            button("Остановить и забыть ПК", () -> select(null));
        }
        if (!ready) return;
        card("Передача по Wi-Fi", false);
        CheckBox fileWifi = option("Wi-Fi Direct и временная сеть", canHost && Boot.settings(this).getBoolean("fileWifi", true));
        fileWifi.setEnabled(canHost);
        fileWifi.setOnCheckedChangeListener((box, on) -> Boot.settings(this).edit().putBoolean("fileWifi", on).apply());
        text("Подтвердите приглашение Wi-Fi Direct от своего ПК. При запросе отключить интернет нажмите «Отмена».", 15);
        card("Мобильный интернет", false);
        if (saved != null) {
            text("ПК сможет использовать мобильный трафик до ввода PIN и видеть заряд и сигнал. Возможно автоматическое переподключение.", 15);
            access("internet", "Раздача через Bluetooth и запуск модема", saved);
            if (enabled("internet", saved)) {
                CheckBox wifi = option("Ускорять через точку Wi-Fi (может отключить Wi-Fi телефона)",
                        canHost && Boot.settings(this).getBoolean("wifi", false));
                wifi.setEnabled(canHost);
                wifi.setOnCheckedChangeListener((box, on) -> Boot.settings(this).edit().putBoolean("wifi", on).apply());
            }
        }
        text("Автоматический запуск точки доступа зависит от версии Android и производителя.", 15);
        TextView status = text(Receiver.status, 15);
        button("Проверить запуск точки доступа", () -> {
            status.setText("Проверяем запуск…");
            new Thread(() -> {
                int reply = Receiver.activate(this);
                runOnUiThread(() -> status.setText(reply == 'S' ? "Android подтвердил запуск."
                    : "Запуск не подтверждён. Откройте настройки модема."));
            }).start();
        });
    }
}
