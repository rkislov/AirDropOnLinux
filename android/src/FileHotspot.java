package ru.altlinux.phonewake;

import android.content.Context;
import android.content.pm.PackageManager;
import android.net.wifi.*;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.*;
import java.io.IOException;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;

/** A local-only reservation is scoped to one accepted file transfer. */
final class FileHotspot implements FileLink.Hotspot {
    private final Context context;

    private FileHotspot(Context context) { this.context = context; }

    @Override public FileLink.Direct direct() {
        return context.getPackageManager().hasSystemFeature(PackageManager.FEATURE_WIFI_DIRECT)
                ? new FileP2p(context) : null;
    }

    static String permission() {
        return PermissionPlan.hotspot(Build.VERSION.SDK_INT);
    }

    static FileHotspot available(Context context) {
        if (!Boot.settings(context).getBoolean("fileWifi", true)
                || context.checkSelfPermission(permission()) != PackageManager.PERMISSION_GRANTED) return null;
        return new FileHotspot(context);
    }

    private static Set<InetAddress> addresses() throws IOException {
        Set<InetAddress> result = new HashSet<>();
        for (NetworkInterface nic : Collections.list(NetworkInterface.getNetworkInterfaces()))
            for (InetAddress ip : Collections.list(nic.getInetAddresses()))
                if (ip instanceof Inet4Address && ip.isSiteLocalAddress()) result.add(ip);
        return result;
    }

    @Override public FileLink.Lease start() throws IOException {
        ConnectivityManager cm = context.getSystemService(ConnectivityManager.class);
        for (Network network : cm.getAllNetworks()) {
            NetworkCapabilities caps = cm.getNetworkCapabilities(network);
            if (caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return null;
        }
        Set<InetAddress> before = addresses();
        CompletableFuture<WifiManager.LocalOnlyHotspotReservation> pending = new CompletableFuture<>();
        WifiManager manager = context.getSystemService(WifiManager.class);
        WifiManager.LocalOnlyHotspotReservation reservation = null;
        boolean transferred = false;
        try {
            manager.startLocalOnlyHotspot(new WifiManager.LocalOnlyHotspotCallback() {
                @Override public void onStarted(WifiManager.LocalOnlyHotspotReservation value) {
                    if (!pending.complete(value)) value.close();
                }
                @Override public void onFailed(int reason) { pending.complete(null); }
                @Override public void onStopped() { pending.complete(null); }
            }, new Handler(Looper.getMainLooper()));
            reservation = pending.get(12, TimeUnit.SECONDS);
            if (reservation == null) return null;
            SoftApConfiguration config = reservation.getSoftApConfiguration();
            if (config == null || config.getSecurityType() != SoftApConfiguration.SECURITY_TYPE_WPA2_PSK
                    || config.getSsid() == null || config.getPassphrase() == null) return null;
            // Do not guess if the system added more than one candidate interface.
            for (int attempt = 0; attempt < 20; attempt++) {
                Set<InetAddress> added = addresses();
                added.removeAll(before);
                if (added.size() > 1) return null;
                if (!added.isEmpty()) {
                    FileLink.Lease lease = new FileLink.Lease(added.iterator().next(), config.getSsid(),
                            config.getPassphrase(), reservation::close);
                    transferred = true;
                    return lease;
                }
                Thread.sleep(150);
            }
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
        } catch (ExecutionException | TimeoutException unavailable) {
            return null;
        } finally {
            // Complete first so a delayed callback cannot leak its reservation.
            pending.complete(null);
            if (!transferred) {
                WifiManager.LocalOnlyHotspotReservation leftover = pending.getNow(null);
                if (leftover != null) leftover.close();
            }
        }
        return null;
    }
}
