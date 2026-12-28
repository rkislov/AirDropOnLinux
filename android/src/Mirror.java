package ru.altlinux.phonewake;

import android.app.*;
import android.content.*;
import android.service.notification.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.*;

public final class Mirror extends NotificationListenerService {
    private final java.util.LinkedHashSet<String> mirrored = new java.util.LinkedHashSet<>();
    private final ThreadPoolExecutor queue = new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS,
            new ArrayBlockingQueue<>(12), new ThreadPoolExecutor.DiscardOldestPolicy());

    static boolean granted(Context c) {
        return c.getSystemService(NotificationManager.class)
                .isNotificationListenerAccessGranted(new ComponentName(c, Mirror.class));
    }

    static boolean allowed(Context c, String peer) {
        return peer != null && peer.equals(Boot.selected(c)) && Boot.permitted(c)
                && peer.equals(Boot.settings(c).getString("notify", null)) && granted(c);
    }

    private static String clean(CharSequence text, int limit) {
        if (text == null) return "";
        return text.subSequence(0, Math.min(text.length(), limit)).toString()
                .replaceAll("[\\p{Cc}\\p{Cf}]", " ").trim();
    }

    private void update(StatusBarNotification item, boolean remove) {
        String peer = Boot.selected(this);
        if (!allowed(this, peer) || !android.os.Process.myUserHandle().equals(item.getUser())
                || getPackageName().equals(item.getPackageName())) return;
        String id = UUID.nameUUIDFromBytes(item.getKey().getBytes(StandardCharsets.UTF_8))
                .toString().replace("-", "");
        if (remove && !mirrored.remove(peer + id)) return;
        Notification n = item.getNotification();
        String label = item.getPackageName();
        String detail = "";
        if (!remove) {
            if (item.isOngoing() || n.visibility == Notification.VISIBILITY_SECRET ||
                    (n.flags & Notification.FLAG_GROUP_SUMMARY) != 0 ||
                    getSystemService(KeyguardManager.class).isDeviceLocked()) return;
            try {
                label = getPackageManager().getApplicationInfo(label, 0).loadLabel(getPackageManager()).toString();
            } catch (Exception ignored) {}
            if (n.visibility == Notification.VISIBILITY_PUBLIC &&
                    peer.equals(Boot.settings(this).getString("detail", null)) && n.extras != null) {
                detail = (clean(n.extras.getCharSequence(Notification.EXTRA_TITLE), 80) + " " +
                        clean(n.extras.getCharSequence(Notification.EXTRA_TEXT), 220)).trim();
                if (detail.matches(".*\\p{Nd}{4,}.*")) detail = "";
            }
        }
        if (!remove) {
            if (mirrored.size() >= 256) mirrored.remove(mirrored.iterator().next());
            mirrored.add(peer + id);
        }
        String app = clean(label, 100), body = detail;
        queue.execute(() -> {
            try {
                if (!allowed(this, peer) || (!remove && getSystemService(KeyguardManager.class).isDeviceLocked()))
                    return;
                String visible = peer.equals(Boot.settings(this).getString("detail", null)) ? body : "";
                Control.send(this, peer, remove ? "SVX1" : "SVN1", remove ? id : id + "\0" + app + "\0" + visible);
            } catch (Exception ignored) { /* Offline peers receive no backlog. */ }
        });
    }

    @Override public void onNotificationPosted(StatusBarNotification item) { update(item, false); }
    @Override public void onNotificationRemoved(StatusBarNotification item) { update(item, true); }
    @Override public void onListenerDisconnected() { queue.getQueue().clear(); }
    @Override public void onDestroy() { queue.shutdownNow(); super.onDestroy(); }
}
