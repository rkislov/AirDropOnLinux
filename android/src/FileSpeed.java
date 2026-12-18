package ru.altlinux.phonewake;

import android.content.Context;
import android.net.*;
import android.os.SystemClock;
import java.net.*;
import java.util.Locale;

final class FileSpeed {
    static InetAddress address(Context context) {
        try {
            ConnectivityManager cm = context.getSystemService(ConnectivityManager.class);
            Network net = cm.getActiveNetwork();
            NetworkCapabilities caps = cm.getNetworkCapabilities(net);
            if (caps == null || !caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    || caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return null;
            LinkProperties props = cm.getLinkProperties(net);
            if (props != null) for (LinkAddress link : props.getLinkAddresses())
                if (link.getAddress() instanceof Inet4Address) return link.getAddress();
        } catch (RuntimeException unavailable) { /* Bluetooth remains available. */ }
        return null;
    }

    private FileProtocol.Entry current;
    private long started, base, last;
    private boolean fast;

    String update(FileProtocol.Entry file, long done, boolean wifi) {
        long now = SystemClock.elapsedRealtime();
        if (file != current || fast != wifi) {
            current = file;
            started = now;
            base = done;
            last = 0;
            fast = wifi;
        }
        if (last != 0 && now - last < 650 && done != file.size) return null;
        last = now;
        double rate = (done - base) * 1000.0 / Math.max(1, now - started);
        String progress = file.size > 0 ? (done * 100 / file.size) + "%" : (done / 1024) + " КиБ";
        String value = (wifi ? "Wi-Fi" : "Bluetooth") + " · " + progress;
        if (rate <= 0) return value;
        value += String.format(Locale.getDefault(), " · %.1f КиБ/с", rate / 1024);
        if (file.size >= 0) {
            long seconds = (long)Math.ceil((file.size - done) / rate);
            value += String.format(Locale.getDefault(), " · осталось %d:%02d", seconds / 60, seconds % 60);
        }
        return value;
    }
}
