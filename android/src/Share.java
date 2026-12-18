package ru.altlinux.phonewake;

import android.app.*;
import android.bluetooth.*;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.os.*;
import android.provider.OpenableColumns;
import android.widget.*;
import java.io.*;
import java.util.*;

public final class Share extends Activity {
    private final ArrayList<Uri> uris = new ArrayList<>();
    private final ArrayList<FileProtocol.Entry> files = new ArrayList<>();
    private final Handler timer = new Handler(Looper.getMainLooper());
    private volatile BluetoothSocket current;
    private volatile boolean closed;
    private volatile long last;
    private TextView status;
    private Button action;
    private String address;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(40, 120, 40, 90);
        status = new TextView(this);
        status.setTextSize(18);
        action = new Button(this);
        action.setText("Закрыть");
        action.setOnClickListener(v -> finish());
        panel.addView(action);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(status);
        panel.addView(scroll);
        setContentView(panel);
        address = Boot.selected(this);
        if (address == null || !Boot.permitted(this)) {
            status.setText("Сначала откройте Phone Link и выберите сопряжённый ПК.");
            return;
        }
        if (getIntent().getAction() == null) {
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*")
                    .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), 1);
        } else prepare(getIntent());
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null) finish();
        else prepare(data);
    }

    private void prepare(Intent data) {
        status.setText("Проверяем файлы…");
        try {
            if (Intent.ACTION_SEND_MULTIPLE.equals(data.getAction()) && data.hasExtra(Intent.EXTRA_STREAM))
                uris.addAll(data.<Uri>getParcelableArrayListExtra(Intent.EXTRA_STREAM));
            else if (data.hasExtra(Intent.EXTRA_STREAM)) uris.add(data.getParcelableExtra(Intent.EXTRA_STREAM));
            else if (data.getClipData() != null) {
                ClipData clip = data.getClipData();
                for (int i = 0; i < clip.getItemCount(); i++) uris.add(clip.getItemAt(i).getUri());
            } else uris.add(data.getData());
            if (uris.isEmpty() || uris.size() > FileProtocol.COUNT) throw new IllegalArgumentException();
            for (Uri uri : uris)
                if (uri == null || !"content".equals(uri.getScheme())) throw new IllegalArgumentException();
        } catch (RuntimeException e) {
            status.setText("Выберите от 1 до 64 файлов через «Поделиться».");
            return;
        }
        new Thread(() -> {
            try {
                StringBuilder summary = new StringBuilder("Отправить на ПК " + address + "?\n\n");
                String[] columns = {OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
                for (Uri uri : uris) {
                    try (Cursor cursor = getContentResolver().query(uri, columns, null, null, null)) {
                        if (cursor == null || !cursor.moveToFirst()) throw new IOException("Файл недоступен");
                        int n = cursor.getColumnIndex(columns[0]), s = cursor.getColumnIndex(columns[1]);
                        FileProtocol.Entry file = new FileProtocol.Entry(n < 0 ? null : cursor.getString(n),
                                s < 0 || cursor.isNull(s) ? -1 : cursor.getLong(s));
                        files.add(file);
                        summary.append(file.name).append('\n');
                    }
                }
                runOnUiThread(() -> {
                    status.setText(summary);
                    action.setText("Отправить · " + files.size());
                    action.setOnClickListener(v -> startTransfer());
                });
            } catch (IOException | RuntimeException e) { result("Не удалось прочитать файлы · " + e.getMessage()); }
        }).start();
    }

    private void result(String text) {
        runOnUiThread(() -> {
            timer.removeCallbacksAndMessages(null);
            status.setText(text);
            action.setText("Закрыть");
            action.setOnClickListener(v -> finish());
        });
    }

    private void startTransfer() {
        action.setText("Отменить");
        action.setOnClickListener(v -> finish());
        status.setText("Подтвердите приём на ПК. Оставьте это окно открытым.");
        last = SystemClock.elapsedRealtime();
        timer.postDelayed(new Runnable() {
            public void run() {
                if (SystemClock.elapsedRealtime() - last > 190000) disconnect();
                else timer.postDelayed(this, 5000);
            }
        }, 5000);
        new Thread(() -> {
            try {
                BluetoothDevice pc = getSystemService(BluetoothManager.class).getAdapter().getRemoteDevice(address);
                if (!address.equals(Boot.selected(this)) || pc.getBondState() != BluetoothDevice.BOND_BONDED)
                    throw new IOException("Повторите сопряжение");
                try (BluetoothSocket socket = pc.createRfcommSocketToServiceRecord(FileProtocol.DESKTOP)) {
                    current = socket;
                    if (closed) return;
                    socket.connect();
                    FileSpeed meter = new FileSpeed();
                    FileProtocol.send(socket.getInputStream(), socket.getOutputStream(), files,
                            i -> getContentResolver().openInputStream(uris.get(i)), (file, done, wifi) -> {
                                last = SystemClock.elapsedRealtime();
                                String line = meter.update(file, done, wifi);
                                if (line != null) runOnUiThread(() -> status.setText(file.name + "\n" + line));
                            }, FileSpeed.address(this), FileHotspot.available(this));
                    result("Сохранено на ПК · " + files.size());
                }
            } catch (IOException | RuntimeException e) { result("Ошибка отправки · " + e.getMessage()); }
        }, "SendFiles").start();
    }

    private void disconnect() {
        BluetoothSocket socket = current;
        if (socket != null) try { socket.close(); } catch (IOException ignored) {}
    }

    @Override protected void onDestroy() {
        closed = true;
        timer.removeCallbacksAndMessages(null);
        disconnect();
        super.onDestroy();
    }
}
