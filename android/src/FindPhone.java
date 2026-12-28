package ru.altlinux.phonewake;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;

public final class FindPhone extends BroadcastReceiver {
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static Ringtone tone;
    private static Runnable expiry;
    private static final int ID = 863;

    static synchronized void stop(Context context) {
        if (expiry != null) main.removeCallbacks(expiry);
        if (tone != null) tone.stop();
        tone = null;
        context.getSystemService(NotificationManager.class).cancel(ID);
    }

    static synchronized boolean control(Context context, String peer, boolean start) {
        if (!peer.equals(Boot.selected(context)) ||
                !peer.equals(Boot.settings(context).getString("ring", null))) return false;
        stop(context);
        if (!start) return true;
        try {
            NotificationManager nm = context.getSystemService(NotificationManager.class);
            nm.createNotificationChannel(new NotificationChannel("search", "Поиск телефона",
                    NotificationManager.IMPORTANCE_LOW));
            if (!nm.areNotificationsEnabled() || nm.getNotificationChannel("search").getImportance() == 0)
                return false;
            tone = RingtoneManager.getRingtone(context, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE));
            if (tone == null) return false;
            PendingIntent end = PendingIntent.getBroadcast(context, ID, new Intent(context, FindPhone.class),
                    PendingIntent.FLAG_IMMUTABLE);
            nm.notify(ID, new Notification.Builder(context, "search")
                    .setSmallIcon(android.R.drawable.ic_lock_idle_alarm).setContentTitle("Связка · Поиск телефона")
                    .setContentText("Нажмите, чтобы остановить сигнал").setOngoing(true)
                    .setContentIntent(end).setDeleteIntent(end)
                    .addAction(new Notification.Action.Builder(null, "Остановить", end).build()).build());
            tone.setLooping(true);
            tone.play();
            expiry = () -> stop(context);
            main.postDelayed(expiry, 25000);
            return true;
        } catch (RuntimeException error) { stop(context); return false; }
    }

    @Override public void onReceive(Context context, Intent intent) { stop(context); }
}
