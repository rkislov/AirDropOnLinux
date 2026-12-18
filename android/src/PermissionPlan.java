package ru.altlinux.phonewake;

import android.Manifest;
import java.util.ArrayList;
import java.util.function.Predicate;

/** Only runtime grants. The OS grants normal manifest permissions at installation. */
final class PermissionPlan {
    static String hotspot(int sdk) {
        return sdk >= 33 ? Manifest.permission.NEARBY_WIFI_DEVICES : Manifest.permission.ACCESS_FINE_LOCATION;
    }

    static String[] missing(int sdk, Predicate<String> granted) {
        ArrayList<String> result = new ArrayList<>();
        if (!granted.test(Manifest.permission.BLUETOOTH_CONNECT))
            result.add(Manifest.permission.BLUETOOTH_CONNECT);
        if (sdk >= 33 && !granted.test(Manifest.permission.POST_NOTIFICATIONS))
            result.add(Manifest.permission.POST_NOTIFICATIONS);
        if (!granted.test(hotspot(sdk))) {
            // Android 12 requires both in one request, including an approximate-to-precise upgrade.
            if (sdk < 33) result.add(Manifest.permission.ACCESS_COARSE_LOCATION);
            result.add(hotspot(sdk));
        }
        return result.toArray(new String[0]);
    }
}
