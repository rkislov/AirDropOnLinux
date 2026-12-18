package ru.altlinux.phonewake;

import android.app.Activity;
import android.bluetooth.*;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.*;
import android.widget.*;

public class Setup extends Activity {
    private LinearLayout panel;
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
        if (code == 1) {
            requested = false;
            if (Boot.permitted(this) && Boot.selected(this) != null) Boot.restore(this);
            render();
        }
    }

    private TextView text(String value, int size) {
        TextView t = new TextView(this);
        t.setText(value);
        t.setTextSize(size);
        t.setTextColor(Color.rgb(27, 44, 66));
        t.setPadding(0, 20, 0, 20);
        panel.addView(t);
        return t;
    }

    private Button button(String value, Runnable action) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setText(value);
        b.setOnClickListener(v -> action.run());
        panel.addView(b);
        return b;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        int margin = Math.round(22 * getResources().getDisplayMetrics().density);
        panel.setPadding(margin, 2 * margin, margin, 2 * margin);
        scroll.addView(panel);
        setContentView(scroll);
    }

    @Override protected void onResume() {
        super.onResume();
        render();
        if (!requested && !Boot.settings(this).getBoolean("askedFileWifi72", false)) {
            String[] missing = missingPermissions();
            if (missing.length > 0) ask(missing);
            else Boot.settings(this).edit().putBoolean("askedFileWifi72", true).apply();
        }
    }

    private void access(String key, String title, String peer) {
        CheckBox option = new CheckBox(this);
        option.setText(title);
        option.setChecked(peer.equals(Boot.settings(this).getString(key, null)));
        option.setOnCheckedChangeListener((box, on) ->
                Boot.settings(this).edit().putString(key, on ? peer : null).apply());
        panel.addView(option);
    }

    private void render() {
        panel.removeAllViews();
        text("Phone Link · Файлы и модем", 26);
        text("Выберите один сопряжённый ПК. Приём команд по Bluetooth возобновится после перезагрузки, в том числе до ввода PIN. Возможен расход мобильного трафика.", 16);
        TextView status = text(Receiver.status, 15);
        Intent service = new Intent(this, Receiver.class);
        String saved = Boot.selected(this);
        if (saved != null) text("Автозапуск для " + saved, 15);
        button("Остановить и забыть ПК", () -> {
            Boot.settings(this).edit().remove("autoFiles").remove("clipboard").remove("peer").remove("internet").remove("wifi").apply();
            stopService(service);
            recreate();
        });
        String[] missing = missingPermissions();
        boolean canHost = checkSelfPermission(FileHotspot.permission()) == PackageManager.PERMISSION_GRANTED;
        if (missing.length > 0) {
            if (!Boot.permitted(this))
                text("Для связи с ПК нужны Bluetooth и уведомления о входящих запросах.", 16);
            if (!canHost)
                text((Build.VERSION.SDK_INT >= 33 ? "Для временной сети нужен доступ к устройствам поблизости."
                    : "Android 12 требует доступ к точному местоположению для временной сети Wi-Fi.")
                    + " Без него доступны Bluetooth и общая сеть Wi-Fi.", 15);
            button("Запросить недостающие разрешения", () -> ask(missing));
            button("Настройки разрешений Android", () -> startActivity(new Intent(
                    android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    android.net.Uri.parse("package:" + getPackageName()))));
            if (!Boot.permitted(this)) return;
        }
        CheckBox fileWifi = new CheckBox(this);
        fileWifi.setText("Использовать Wi-Fi Direct и временную сеть для файлов");
        fileWifi.setChecked(canHost && Boot.settings(this).getBoolean("fileWifi", true));
        fileWifi.setEnabled(canHost);
        fileWifi.setOnCheckedChangeListener((box, on) ->
                Boot.settings(this).edit().putBoolean("fileWifi", on).apply());
        panel.addView(fileWifi);
        text("Подтвердите приглашение Wi-Fi Direct от своего ПК, если Android его покажет. При запросе отключить интернет нажмите «Отмена».", 15);
        text("Для файлов выберите ПК ниже. Разрешать мобильный интернет не нужно. Подтвердите приём в уведомлении.", 15);
        if (saved != null) {
            access("autoFiles", "Принимать файлы с выбранного ПК без подтверждения", saved);
            access("clipboard", "Разрешить обмен текстом буфера с выбранным ПК", saved);
            button("Отправить файлы на ПК…", () -> startActivity(new Intent(this, Share.class)));
            button("Отправить папку на ПК…", () -> startActivity(new Intent(this, Share.class).setAction("folder")));
            button("Синхронизация буфера…", () -> {
                if (TextSync.permitted(this, saved)) startActivity(new Intent(this, TextSync.class));
                else status.setText("Сначала разрешите обмен текстом с выбранным ПК.");
            });
        }
        text("Android может запретить автоматическую раздачу. В этом случае нажмите уведомление, чтобы открыть настройки модема.", 15);
        button("Проверить включение точки сейчас", () -> {
            status.setText("Проверяем запуск…");
            new Thread(() -> {
                int reply = Receiver.activate(this);
                runOnUiThread(() -> status.setText(reply == 'S' ? "Android подтвердил запуск."
                    : "Запуск не подтверждён. Для раздачи откройте настройки модема."));
            }).start();
        });
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        if (adapter == null || !adapter.isEnabled() || adapter.getBondedDevices().isEmpty()) {
            text("Включите Bluetooth, выполните сопряжение в настройках и вернитесь сюда.", 16);
            return;
        }
        CheckBox internet = new CheckBox(this);
        internet.setText("Разрешить выбранному ПК мобильный интернет через Bluetooth, включая время до ввода PIN");
        internet.setChecked(saved != null && saved.equals(Boot.settings(this).getString("internet", null)));
        panel.addView(internet);
        text("Этот ПК сможет видеть заряд и уровень сотового сигнала в меню сети. После обрыва он может автоматически восстановить подключение.", 15);
        CheckBox wifi = new CheckBox(this);
        wifi.setText("Ускорять через локальную точку Wi-Fi (может отключить Wi-Fi телефона)");
        wifi.setEnabled(canHost);
        wifi.setChecked(canHost && Boot.settings(this).getBoolean("wifi", false));
        panel.addView(wifi);
        text("Для сохранения разрешений нажмите кнопку нужного ПК ниже.", 15);
        text("Выберите доверенный ПК", 19);
        for (BluetoothDevice device : adapter.getBondedDevices()) {
            String address = device.getAddress();
            button("Разрешить с автозапуском · " + device.getName() + "\n" + address, () -> {
                boolean boost = internet.isChecked() && wifi.isChecked();
                if (!address.equals(saved)) Boot.settings(this).edit().remove("autoFiles").remove("clipboard").apply();
                stopService(service);
                Boot.settings(this).edit().putString("peer", address)
                    .putString("internet", internet.isChecked() ? address : null).putBoolean("wifi", boost).apply();
                if (Boot.restore(this)) recreate();
                else status.setText("Не удалось запустить приём. Проверьте разрешения.");
            });
        }
    }
}
