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
        result.putBoolean("secure", ctx.getSystemService(KeyguardManager.class).isDeviceSecure());
        result.putBoolean("device_locked", ctx.getSystemService(KeyguardManager.class).isDeviceLocked());
        result.putBoolean("locked", ctx.getSystemService(KeyguardManager.class).isKeyguardLocked());
        for (int i=0; i<30 && !Bridge.permitted(); i++) SystemClock.sleep(100);
        result.putBoolean("granted", Bridge.permitted());
        result.putBoolean("direct", Receiver.direct(ctx));
        int reply = Receiver.direct(ctx) ? Receiver.activate(ctx) : 'D';
        result.putString("reply", Character.toString((char) reply));
        boolean started = reply == 'S';
        result.putBoolean("started", started);
        finish(started ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }
}
