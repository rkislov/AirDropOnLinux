package ru.altlinux.phonewake;

import java.util.*;

public final class PermissionHarness {
    private static void check(int sdk, Set<String> granted, String... names) {
        String[] result = PermissionPlan.missing(sdk, granted::contains);
        String[] expected = Arrays.stream(names).map(n -> "android.permission." + n).toArray(String[]::new);
        if (!Arrays.equals(result, expected)) throw new AssertionError(sdk + " " + Arrays.toString(result));
    }

    public static void main(String[] args) {
        for (int sdk = 31; sdk <= 37; sdk++) {
            Set<String> granted = new HashSet<>();
            if (sdk < 33) {
                check(sdk, granted, "BLUETOOTH_CONNECT", "ACCESS_COARSE_LOCATION", "ACCESS_FINE_LOCATION");
                granted.add("android.permission.BLUETOOTH_CONNECT");
                granted.add("android.permission.ACCESS_COARSE_LOCATION");
                check(sdk, granted, "ACCESS_COARSE_LOCATION", "ACCESS_FINE_LOCATION");
                granted.add("android.permission.ACCESS_FINE_LOCATION");
            } else {
                check(sdk, granted, "BLUETOOTH_CONNECT", "POST_NOTIFICATIONS", "NEARBY_WIFI_DEVICES");
                granted.add("android.permission.BLUETOOTH_CONNECT");
                granted.add("android.permission.POST_NOTIFICATIONS");
                check(sdk, granted, "NEARBY_WIFI_DEVICES");
                granted.add("android.permission.NEARBY_WIFI_DEVICES");
            }
            check(sdk, granted);
        }
        System.out.println("Runtime permission plan API 31–37 OK");
    }
}
