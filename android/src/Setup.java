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
        panel.removeAllViews();
        text("Phone Link · Модем", 26);
        text("Разрешите одному сопряжённому ПК включать точку доступа по Bluetooth при заблокированном экране. Возможен расход мобильного трафика.", 16);
        TextView status = text(Receiver.status, 15);
        Intent service = new Intent(this, Receiver.class);
        button("Остановить приём", () -> {
            stopService(service);
            status.setText("Приём остановлен. Уже включённую точку выключите отдельно.");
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
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        if (adapter == null || !adapter.isEnabled() || adapter.getBondedDevices().isEmpty()) {
            text("Включите Bluetooth, выполните сопряжение в настройках и вернитесь сюда.", 16);
            return;
        }
        text("На Android 16 и новее приёмник пробует системный запуск. Если он недоступен, настройте сценарий телефона на уведомление PL_HOTSPOT_ON от этого приложения. Действие — включить мобильную точку доступа.", 15);
        button("Проверить сценарий сейчас", () -> status.setText(Receiver.trigger(this)
            ? "Проверьте, включилась ли точка доступа." : "Разрешите уведомления приложения."));
        text("Выберите доверенный ПК", 19);
        for (BluetoothDevice device : adapter.getBondedDevices()) {
            String address = device.getAddress();
            button("Разрешить · " + device.getName() + "\n" + address, () -> {
                startForegroundService(service.putExtra("peer", address));
                status.setText("Запуск приёма для " + address + ". Проверьте уведомление.");
            });
        }
    }
}
