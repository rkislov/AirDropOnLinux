package ru.altlinux.phonewake;

import android.app.*;
import android.content.Context;
import android.os.*;

// For disposable emulators only. The test address is not a bond and cannot authorize a client.
public class Smoke extends Instrumentation {
    private String mode;
    @Override public void onCreate(Bundle args) {
        mode = args.getString("mode", "probe");
        start();
    }

    @Override public void onStart() {
        Context ctx = getTargetContext();
        Bundle result = new Bundle();
        if ("arm".equals(mode) || "forget".equals(mode)) {
            boolean armed = "arm".equals(mode);
            Boot.settings(ctx).edit().putString("peer", armed ? "02:00:00:00:01:02" : null).commit();
            result.putBoolean("selected", Boot.selected(ctx) != null);
            finish(Activity.RESULT_OK, result);
            return;
        }
        KeyguardManager keyguard = ctx.getSystemService(KeyguardManager.class);
        result.putBoolean("interactive", ctx.getSystemService(PowerManager.class).isInteractive());
        result.putBoolean("secure", keyguard.isDeviceSecure());
        result.putBoolean("locked", keyguard.isDeviceLocked());
        int reply = Receiver.activate(ctx);
        result.putString("reply", Character.toString((char) reply));
        SystemClock.sleep(500);
        boolean found = false;
        for (android.service.notification.StatusBarNotification item :
                ctx.getSystemService(NotificationManager.class).getActiveNotifications()) {
            if (item.getId() == 2 && item.getNotification().contentIntent != null) found = true;
        }
        result.putBoolean("manual_notification", found);
        finish(reply == 'S' || (reply == 'M' && found) ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }
}
