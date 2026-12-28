package ru.altlinux.phonewake;

import android.app.*;
import android.bluetooth.*;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

final class FileInbox extends Thread implements Closeable {
    private static final String CHANNEL = "files";
    private static final int REQUEST = 70;
    private static volatile FileInbox active;
    private final Context context;
    private final NotificationManager notices;
    private volatile BluetoothServerSocket server;
    private volatile BluetoothSocket current;
    private volatile boolean stopped;
    private volatile long last;
    private volatile CompletableFuture<Boolean> answer;
    private volatile CompletableFuture<Void> ready;
    private volatile String token, description;

    FileInbox(Context context) {
        super("PhoneLinkFiles");
        this.context = context;
        notices = context.getSystemService(NotificationManager.class);
        notices.createNotificationChannel(new NotificationChannel(CHANNEL, "Файлы", NotificationManager.IMPORTANCE_HIGH));
    }

    private Notification.Builder notice(String title, String text) {
        return new Notification.Builder(context, CHANNEL).setSmallIcon(android.R.drawable.stat_sys_download)
                .setVisibility(Notification.VISIBILITY_PRIVATE).setContentTitle(title).setContentText(text);
    }

    static void prompt(Activity activity) {
        FileInbox inbox = active;
        if (inbox == null || !activity.getIntent().getStringExtra("token").equals(inbox.token)) {
            activity.finish();
            return;
        }
        CompletableFuture<Boolean> result = inbox.answer;
        if (result == null) { activity.finish(); return; }
        new AlertDialog.Builder(activity).setTitle("Принять файлы с ПК?")
                .setMessage(inbox.description)
                .setPositiveButton("Принять", (d, w) -> result.complete(true))
                .setNegativeButton("Отклонить", (d, w) -> result.complete(false))
                .setOnCancelListener(d -> result.complete(false)).show();
        CompletableFuture<Void> connected = inbox.ready;
        result.whenComplete((accepted, error) -> activity.runOnUiThread(() -> {
            if (!Boolean.TRUE.equals(accepted)) { activity.finish(); return; }
            android.widget.TextView message = new android.widget.TextView(activity);
            message.setGravity(android.view.Gravity.CENTER);
            message.setText("Подключаемся к ПК…\nПодготовка Wi-Fi может занять до минуты.");
            activity.setContentView(message);
            connected.whenComplete((v, e) -> activity.runOnUiThread(activity::finish));
        }));
    }

    private class Downloads implements FileProtocol.Target {
        private final ContentResolver resolver = context.getContentResolver();
        private Uri pending;
        private boolean accepted;
        private int index, count;
        private FileProtocol.Entry previous;
        private Uri saved;

        public boolean confirm(List<FileProtocol.Entry> files) {
            count = files.size();
            String pc = Boot.selected(context);
            if (pc != null && pc.equals(Boot.settings(context).getString("autoFiles", null))
                    && !stopped && !context.getSystemService(KeyguardManager.class).isDeviceLocked()) {
                accepted = true;
                return true;
            }
            StringBuilder details = new StringBuilder(Boot.selected(context) + "\nDownload/Phone Link\n\n");
            for (FileProtocol.Entry file : files)
                details.append(file.name).append(" · ").append(file.size < 0 ? "размер неизвестен"
                        : android.text.format.Formatter.formatFileSize(context, file.size)).append('\n');
            description = details.toString();
            token = UUID.randomUUID().toString();
            ready = new CompletableFuture<>();
            answer = new CompletableFuture<>();
            active = FileInbox.this;
            Intent open = new Intent(context, Consent.class).putExtra("token", token);
            PendingIntent action = PendingIntent.getActivity(context, REQUEST, open,
                    PendingIntent.FLAG_CANCEL_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            try {
                notices.notify(REQUEST, notice("Файлов с ПК · " + files.size(), "Нажмите для просмотра и подтверждения")
                        .setContentIntent(action).setTimeoutAfter(90000).build());
                accepted = answer.get(90, TimeUnit.SECONDS) && !stopped;
                return accepted;
            } catch (InterruptedException | ExecutionException | TimeoutException e) {
                return false;
            } finally {
                answer.complete(false);
                active = null;
                notices.cancel(REQUEST);
            }
        }

        public OutputStream create(FileProtocol.Entry file) throws IOException {
            ContentValues values = new ContentValues();
            int slash = file.name.lastIndexOf('/');
            String leaf = file.name.substring(slash + 1);
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, leaf);
            String ext = leaf.substring(leaf.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
            String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
            values.put(MediaStore.MediaColumns.MIME_TYPE, mime == null ? "application/octet-stream" : mime);
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Phone Link/" + file.name.substring(0, slash + 1));
            values.put(MediaStore.MediaColumns.IS_PENDING, 1);
            pending = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (pending == null) throw new IOException("Не удалось создать файл");
            OutputStream out = resolver.openOutputStream(pending);
            if (out == null) throw new IOException("Не удалось открыть файл");
            return out;
        }

        public void publish() throws IOException {
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.IS_PENDING, 0);
            if (resolver.update(pending, values, null, null) != 1) throw new IOException("Ошибка сохранения");
            saved = pending;
            pending = null;
        }

        public void abort() {
            if (pending != null) resolver.delete(pending, null, null);
        }
    }

    private static void close(Closeable c) {
        if (c != null) try { c.close(); } catch (IOException ignored) {}
    }

    public void close() {
        stopped = true;
        interrupt();
        close(server);
        close(current);
    }

    @Override public void run() {
        BluetoothAdapter adapter = context.getSystemService(BluetoothManager.class).getAdapter();
        while (!stopped && adapter != null) {
            try (BluetoothServerSocket listener = adapter.listenUsingRfcommWithServiceRecord(
                    "Phone Link Files", FileProtocol.ANDROID)) {
                server = listener;
                while (!stopped) {
                    Downloads target = new Downloads();
                    BluetoothSocket incoming = listener.accept();
                    try (BluetoothSocket socket = incoming) {
                        last = SystemClock.elapsedRealtime();
                        current = socket;
                        BluetoothDevice peer = socket.getRemoteDevice();
                        if (stopped || !context.getSystemService(UserManager.class).isUserUnlocked()
                                || peer.getBondState() != BluetoothDevice.BOND_BONDED
                                || !peer.getAddress().equals(Boot.selected(context))) continue;
                        last = SystemClock.elapsedRealtime();
                        PushbackInputStream input = new PushbackInputStream(socket.getInputStream(), 4);
                        byte[] magic = new byte[4];
                        new DataInputStream(input).readFully(magic);
                        String command = new String(magic, java.nio.charset.StandardCharsets.US_ASCII);
                        if ("SVL1".equals(command) || "SVT1".equals(command) ||
                                "SVG1".equals(command) || "SVA1".equals(command)) {
                            Library.serve(context, peer.getAddress(), command, input, socket,
                                    () -> last = SystemClock.elapsedRealtime());
                            continue;
                        }
                        if ("SVR1".equals(command) || "SVS1".equals(command)) {
                            boolean ok = FindPhone.control(context, peer.getAddress(), "SVR1".equals(command));
                            socket.getOutputStream().write(ok ? 'K' : 'N');
                            continue;
                        }
                        int type = java.nio.ByteBuffer.wrap(magic).getInt();
                        if (type == TextSync.MAGIC || type == TextSync.IMAGE) {
                            TextSync.receive(context, peer.getAddress(), type, input, socket.getOutputStream());
                            continue;
                        }
                        input.unread(magic);
                        FileSpeed meter = new FileSpeed();
                        try (TransferNotice.Job notification = new TransferNotice.Job(context, 72, () -> close(socket))) {
                            if (FileProtocol.receive(input, socket.getOutputStream(), target,
                                    (f, n, wifi) -> {
                                        if (ready != null) ready.complete(null);
                                        if (target.previous != f) { target.index++; target.previous = f; }
                                        notification.checkpoint();
                                        last = SystemClock.elapsedRealtime();
                                        String line = meter.update(f, n, wifi);
                                        if (line != null) notification.update(target.index + "/" + target.count + " · " + f.name, line);
                                    }, FileSpeed.address(context), FileHotspot.available(context),
                                    new File(context.getCacheDir(), "files-plf2"), peer.getAddress())) {
                                Notification.Builder done = notice("Получено файлов · " + target.count, "Download/Phone Link");
                                Intent show = new Intent(android.app.DownloadManager.ACTION_VIEW_DOWNLOADS);
                                done.setContentIntent(PendingIntent.getActivity(context, 73, show, PendingIntent.FLAG_IMMUTABLE));
                                if (target.count == 1 && target.saved != null) {
                                    Intent open = new Intent(Intent.ACTION_VIEW).setDataAndType(target.saved,
                                            context.getContentResolver().getType(target.saved))
                                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                                    done.addAction(new Notification.Action.Builder(null, "Открыть файл",
                                            PendingIntent.getActivity(context, 74, open, PendingIntent.FLAG_IMMUTABLE)).build());
                                }
                                notices.notify(71, done.setAutoCancel(true).build());
                            }
                        }
                    } catch (IOException | RuntimeException e) {
                        if (target.accepted && !stopped) notices.notify(71, notice("Передача прервана",
                                "Для докачки отправьте тот же файл повторно").build());
                    } finally {
                        if (ready != null) ready.complete(null);
                        notices.cancel(72);
                        current = null;
                    }
                }
            } catch (IOException | RuntimeException e) {
                try { Thread.sleep(5000); } catch (InterruptedException ignored) {}
            }
        }
    }

    void checkTimeout() {
        BluetoothSocket socket = current;
        if (socket != null && SystemClock.elapsedRealtime() - last > 190000) close(socket);
    }
}
