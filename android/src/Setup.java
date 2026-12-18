package ru.altlinux.phonewake;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.*;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.*;
import android.widget.*;
import java.util.ArrayList;

public class Setup extends Activity {
    private LinearLayout panel;
    private boolean requestingWifi;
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
        if (requestingWifi) {
            requestingWifi = false;
            return;
        }
        panel.removeAllViews();
        text("Phone Link · Файлы и модем", 26);
        text("Выберите один сопряжённый ПК. Приём команд по Bluetooth возобновится после перезагрузки, в том числе до ввода PIN. Возможен расход мобильного трафика.", 16);
        TextView status = text(Receiver.status, 15);
        Intent service = new Intent(this, Receiver.class);
        String saved = Boot.selected(this);
        if (saved != null) text("Автозапуск для " + saved, 15);
        button("Остановить и забыть ПК", () -> {
            Boot.settings(this).edit().remove("peer").remove("internet").remove("wifi").apply();
            stopService(service);
            recreate();
        });
        ArrayList<String> missing = new ArrayList<>();
        if (checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED)
            missing.add(Manifest.permission.BLUETOOTH_CONNECT);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            missing.add(Manifest.permission.POST_NOTIFICATIONS);
        if (!missing.isEmpty()) {
            button("Разрешить Bluetooth и уведомления", () -> requestPermissions(missing.toArray(new String[0]), 1));
            return;
        }
        text("Для файлов выберите ПК ниже. Разрешать мобильный интернет не нужно. Подтвердите приём в уведомлении.", 15);
        if (saved != null) button("Отправить файлы на ПК…", () -> startActivity(new Intent(this, Share.class)));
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
        wifi.setChecked(Boot.settings(this).getBoolean("wifi", false));
        panel.addView(wifi);
        text("Для сохранения разрешений нажмите кнопку нужного ПК ниже.", 15);
        text("Выберите доверенный ПК", 19);
        for (BluetoothDevice device : adapter.getBondedDevices()) {
            String address = device.getAddress();
            button("Разрешить с автозапуском · " + device.getName() + "\n" + address, () -> {
                boolean boost = internet.isChecked() && wifi.isChecked();
                String permission = Build.VERSION.SDK_INT >= 33 ? Manifest.permission.NEARBY_WIFI_DEVICES
                    : Manifest.permission.ACCESS_FINE_LOCATION;
                if (boost && checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
                    requestingWifi = true;
                    requestPermissions(Build.VERSION.SDK_INT >= 33 ? new String[]{permission}
                        : new String[]{Manifest.permission.ACCESS_COARSE_LOCATION, permission}, 2);
                    status.setText("После выдачи разрешения повторите выбор ПК.");
                    return;
                }
                stopService(service);
                Boot.settings(this).edit().putString("peer", address)
                    .putString("internet", internet.isChecked() ? address : null).putBoolean("wifi", boost).apply();
                if (Boot.restore(this)) recreate();
                else status.setText("Не удалось запустить приём. Проверьте разрешения.");
            });
        }
    }
}
