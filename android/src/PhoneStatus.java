package ru.altlinux.phonewake;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.BatteryManager;
import android.telephony.SignalStrength;
import android.telephony.SubscriptionManager;
import android.telephony.TelephonyManager;

/** Only percentage and the coarse radio level. 255 denotes missing data. */
final class PhoneStatus {
    static byte[] read(Context context) {
        int battery = 255, signal = 255;
        try {
            Intent state = context.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (state != null && state.getBooleanExtra(BatteryManager.EXTRA_PRESENT, true)) {
                int level = state.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
                int scale = state.getIntExtra(BatteryManager.EXTRA_SCALE, 0);
                if (scale > 0 && level >= 0 && level <= scale)
                    battery = Math.round(level * 100f / scale);
            }
        } catch (RuntimeException unavailable) { /* Keep the radio reading independent. */ }
        try {
            TelephonyManager manager = context.getSystemService(TelephonyManager.class);
            int sub = SubscriptionManager.getActiveDataSubscriptionId();
            if (SubscriptionManager.isValidSubscriptionId(sub)) manager = manager.createForSubscriptionId(sub);
            SignalStrength strength = manager.getSignalStrength();
            if (strength != null) {
                int level = strength.getLevel();
                if (level >= 0 && level <= 4) signal = level;
            }
        } catch (RuntimeException unavailable) { /* Unsupported modem or OEM restrictions. */ }
        return new byte[]{(byte)battery, (byte)signal};
    }
}
