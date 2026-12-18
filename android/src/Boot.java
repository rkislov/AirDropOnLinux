package ru.altlinux.phonewake;

import android.Manifest;
import android.bluetooth.BluetoothAdapter;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.Build;

public final class Boot extends BroadcastReceiver {
    static SharedPreferences settings(Context context) {
        return context.createDeviceProtectedStorageContext()
                .getSharedPreferences("receiver", Context.MODE_PRIVATE);
    }

    static String selected(Context context) {
        String address = settings(context).getString("peer", null);
        return BluetoothAdapter.checkBluetoothAddress(address) ? address : null;
    }

    static boolean permitted(Context context) {
        return context.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)
                    == PackageManager.PERMISSION_GRANTED &&
                (Build.VERSION.SDK_INT < 33 || context.checkSelfPermission(
                    Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED);
    }

    static boolean restore(Context context) {
        if (selected(context) == null || !permitted(context)) return false;
        try {
            context.startForegroundService(new Intent(context, Receiver.class));
            return true;
        } catch (IllegalStateException | SecurityException denied) {
            Receiver.status = "Система запретила запуск службы.";
            return false;
        }
    }

    @Override public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (Intent.ACTION_LOCKED_BOOT_COMPLETED.equals(action) ||
                Intent.ACTION_BOOT_COMPLETED.equals(action) ||
                Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) restore(context);
    }
}
