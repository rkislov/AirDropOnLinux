package ru.altlinux.phonewake;

import android.app.*;
import android.content.Context;
import android.os.*;

// For disposable emulators only. May enable tethering if the OS permits it.
public class Smoke extends Instrumentation {
    @Override public void onCreate(Bundle args) { start(); }

    @Override public void onStart() {
        Context ctx = getTargetContext();
        Bundle result = new Bundle();
        result.putBoolean("interactive", ctx.getSystemService(PowerManager.class).isInteractive());
        result.putBoolean("locked", ctx.getSystemService(KeyguardManager.class).isKeyguardLocked());
        result.putBoolean("system_started", Build.VERSION.SDK_INT >= 36 && Receiver.SystemHotspot.start(ctx));
        result.putBoolean("posted", Receiver.trigger(ctx));
        SystemClock.sleep(500);
        boolean found = false;
        for (android.service.notification.StatusBarNotification item :
                ctx.getSystemService(NotificationManager.class).getActiveNotifications()) {
            if ("PL_HOTSPOT_ON".equals(item.getNotification().extras.getString(Notification.EXTRA_TEXT)))
                found = true;
        }
        result.putBoolean("notification_active", found);
        finish(found ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }
}
