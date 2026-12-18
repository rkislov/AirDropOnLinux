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
        text("Запуск без сценариев", 20);
        text("Shizuku 13+ через отладку даёт приложению расширенные системные права. После перезагрузки запустите Shizuku снова. На Android 12–15 поддержка экспериментальная.", 15);
        TextView state = text(Receiver.direct(this) ? (Bridge.permitted()
            ? "Shizuku · доступ разрешён" : "Shizuku · ожидаем разрешение или запуск")
            : "Обычный режим · системный API или уведомление", 15);
        button("Использовать Shizuku", () -> {
            try {
                if (!rikka.shizuku.Shizuku.pingBinder() || rikka.shizuku.Shizuku.getVersion() < 13 ||
                        rikka.shizuku.Shizuku.getUid() != 2000) {
                    state.setText("Запустите Shizuku 13+ через отладку и откройте приложение заново.");
                    return;
                }
                getSharedPreferences("mode", MODE_PRIVATE).edit().putBoolean("direct", true).apply();
                if (Bridge.permitted()) state.setText("Shizuku · доступ разрешён");
                else rikka.shizuku.Shizuku.requestPermission(4);
            } catch (RuntimeException error) {
                state.setText("Не удалось запросить доступ к Shizuku.");
            }
        });
        button("Проверить запуск точки сейчас", () -> {
            if (!Receiver.direct(this)) {
                state.setText("Сначала выберите Shizuku.");
                return;
            }
            state.setText("Запрашиваем включение точки доступа…");
            new Thread(() -> {
                boolean started = Bridge.start(this);
                runOnUiThread(() -> state.setText(started
                    ? "Android подтвердил запуск. Выключите точку после проверки."
                    : "Запуск не подтверждён. Проверьте Shizuku и ограничения раздачи."));
            }).start();
        });
        button("Вернуть обычный режим", () -> {
            getSharedPreferences("mode", MODE_PRIVATE).edit().putBoolean("direct", false).apply();
            state.setText("Обычный режим. Отозвать разрешение можно в Shizuku.");
        });
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        if (adapter == null || !adapter.isEnabled() || adapter.getBondedDevices().isEmpty()) {
            text("Включите Bluetooth, выполните сопряжение в настройках и вернитесь сюда.", 16);
            return;
        }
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
