package ru.altlinux.phonewake;

import android.app.*;
import android.content.*;
import android.os.SystemClock;
import java.io.IOException;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

public final class TransferNotice extends BroadcastReceiver {
    private static final ConcurrentHashMap<String, Job> jobs = new ConcurrentHashMap<>();

    @Override public void onReceive(Context context, Intent intent) {
        Job job = jobs.get(intent.getStringExtra("token"));
        if (job != null) job.control(intent.getAction());
    }

    static final class Job implements AutoCloseable {
        private final String token = UUID.randomUUID().toString();
        private final Context context;
        private final NotificationManager notices;
        private final Runnable cancel;
        private final int id;
        private volatile long paused;
        private String title = "Phone Link", message = "Передача файлов";

        Job(Context context, int id, Runnable cancel) {
            this.context = context;
            this.id = id;
            this.cancel = cancel;
            notices = context.getSystemService(NotificationManager.class);
            notices.createNotificationChannel(new NotificationChannel("progress", "Передача файлов",
                    NotificationManager.IMPORTANCE_LOW));
            jobs.put(token, this);
        }

        private PendingIntent intent(String verb) {
            return PendingIntent.getBroadcast(context, token.hashCode(),
                    new Intent(context, TransferNotice.class).setAction(verb).putExtra("token", token),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        }

        void control(String verb) {
            if ("cancel".equals(verb)) {
                paused = 0;
                cancel.run();
            } else {
                paused = paused == 0 ? SystemClock.elapsedRealtime() + 60000 : 0;
                update(title, message);
            }
        }

        void checkpoint() {
            while (SystemClock.elapsedRealtime() < paused) SystemClock.sleep(150);
            paused = 0;
        }

        synchronized void update(String file, String line) {
            if (!jobs.containsKey(token)) return;
            title = file;
            message = line;
            String text = paused == 0 ? line : "Пауза до 60 секунд · " + line;
            notices.notify(id, new Notification.Builder(context, "progress")
                    .setSmallIcon(android.R.drawable.stat_sys_download)
                    .setContentTitle(file).setContentText(text)
                    .setStyle(new Notification.BigTextStyle().bigText(text))
                    .setVisibility(Notification.VISIBILITY_PRIVATE)
                    .setOngoing(true).setOnlyAlertOnce(true)
                    .addAction(new Notification.Action.Builder(null, paused == 0 ? "Пауза" : "Продолжить", intent("pause")).build())
                    .addAction(new Notification.Action.Builder(null, "Отменить", intent("cancel")).build()).build());
        }

        @Override public synchronized void close() {
            jobs.remove(token);
            notices.cancel(id);
        }
    }
}
