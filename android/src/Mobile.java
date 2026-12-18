package ru.altlinux.phonewake;

import android.content.Context;
import android.net.*;
import android.net.wifi.*;
import android.os.*;
import java.io.*;
import java.net.*;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;

final class Mobile implements Closeable {
    private final Context context;
    private final ConnectivityManager manager;
    private final CountDownLatch ready = new CountDownLatch(1);
    private volatile Network cellular;
    private volatile Handover handover;
    private volatile boolean closed;
    private volatile ServerSocket listener;
    private volatile Socket fast;
    private volatile WifiManager.LocalOnlyHotspotReservation hotspot;
    private final ConnectivityManager.NetworkCallback callback = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network network) { cellular = network; ready.countDown(); }
        @Override public void onLost(Network network) {
            if (!network.equals(cellular)) return;
            cellular = null;
            // Keep short modem transitions local. On prolonged loss let the PC
            // remove stale routes and retry with a fresh cellular request.
            new Handler(Looper.getMainLooper()).postDelayed(() -> {
                Handover active = handover;
                if (!closed && cellular == null && active != null)
                    new Thread(active::close, "PhoneLink-mobile-lost").start();
            }, 10000);
        }
        @Override public void onUnavailable() { ready.countDown(); }
    };

    Mobile(Context context) {
        this.context = context;
        manager = context.getSystemService(ConnectivityManager.class);
    }

    void serve(Closeable client, InputStream input, OutputStream output) throws IOException {
        serve(client, input, output, false);
    }

    void serve(Closeable client, InputStream input, OutputStream output, boolean routed) throws IOException {
        serve(client, input, output, routed, false);
    }

    void serve(Closeable client, InputStream input, OutputStream output, boolean routed, boolean seamless) throws IOException {
        NetworkRequest request = new NetworkRequest.Builder()
            .addTransportType(NetworkCapabilities.TRANSPORT_CELLULAR)
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build();
        manager.requestNetwork(request, callback, 10000);
        try { ready.await(11, TimeUnit.SECONDS); }
        catch (InterruptedException stopped) { return; }
        if (cellular == null) { output.write('N'); return; }
        LinkProperties properties = manager.getLinkProperties(cellular);
        boolean ipv6 = properties != null && properties.getRoutes().stream().anyMatch(
            route -> route.isDefaultRoute() && route.getDestination().getAddress() instanceof Inet6Address);
        output.write(routed ? (ipv6 ? '6' : '4') : 'R');
        Wire radio = new Wire(client, input, output, null);
        if (seamless) handover = new Handover(radio);
        Relay bt = new Relay(seamless ? handover : radio, this::connect, this::datagram);
        bt.status = () -> PhoneStatus.read(context);
        if (Boot.settings(context).getBoolean("wifi", false)) startWifi(bt);
        bt.serve();
    }

    private List<InetAddress> destinations(Network network, String host, int port) throws IOException {
        if (closed || network == null || port == 0) throw new IOException();
        // Virtual DNS peer on the TUN link. Use only DNS servers supplied by Android.
        if (host.equals("198.18.42.1") && port == 53) {
            LinkProperties properties = manager.getLinkProperties(network);
            if (properties == null || properties.getDnsServers().isEmpty()) throw new IOException();
            return properties.getDnsServers();
        }
        List<InetAddress> result = new ArrayList<>();
        for (InetAddress ip : network.getAllByName(host)) {
            if (ip.isAnyLocalAddress() || ip.isLoopbackAddress() || ip.isLinkLocalAddress()
                    || ip.isSiteLocalAddress() || ip.isMulticastAddress()) continue;
            byte[] raw = ip.getAddress();
            if (ip instanceof Inet6Address && (raw[0] & 0xfe) == 0xfc) continue;
            if (ip instanceof Inet4Address && ((raw[0] & 255) == 0 || (raw[0] & 255) >= 240
                    || (raw[0] == 100 && (raw[1] & 192) == 64))) continue;
            result.add(ip);
        }
        return result;
    }

    private DatagramSocket datagram(String host, int port) throws IOException {
        Network network = cellular;
        for (InetAddress ip : destinations(network, host, port)) {
            DatagramSocket socket = new DatagramSocket();
            try {
                network.bindSocket(socket);
                socket.connect(new InetSocketAddress(ip, port));
                return socket;
            } catch (IOException failure) { socket.close(); }
        }
        throw new IOException();
    }

    private Socket connect(String host, int port) throws IOException {
        Network network = cellular;
        for (InetAddress ip : destinations(network, host, port)) {
            Socket socket = network.getSocketFactory().createSocket();
            try {
                if (closed) throw new IOException();
                socket.connect(new InetSocketAddress(ip, port), 6000);
                return socket;
            } catch (IOException failure) { Relay.drop(socket); }
        }
        throw new IOException();
    }

    private static Set<InetAddress> addresses() throws IOException {
        Set<InetAddress> result = new HashSet<>();
        for (NetworkInterface nic : Collections.list(NetworkInterface.getNetworkInterfaces()))
            for (InetAddress ip : Collections.list(nic.getInetAddresses()))
                if (ip instanceof Inet4Address && ip.isSiteLocalAddress()) result.add(ip);
        return result;
    }

    private void startWifi(Relay bt) {
        try {
            Set<InetAddress> before = addresses();
            context.getSystemService(WifiManager.class).startLocalOnlyHotspot(
                new WifiManager.LocalOnlyHotspotCallback() {
                    @Override public void onStarted(WifiManager.LocalOnlyHotspotReservation reservation) {
                        hotspot = reservation;
                        if (closed) { reservation.close(); return; }
                        new Thread(() -> offer(bt, before, reservation), "PhoneLink-WiFi").start();
                    }
                }, new Handler(Looper.getMainLooper()));
        } catch (IOException | RuntimeException unavailable) { /* Bluetooth stays active. */ }
    }

    private void offer(Relay bt, Set<InetAddress> before, WifiManager.LocalOnlyHotspotReservation reservation) {
        try (ServerSocket server = new ServerSocket()) {
            listener = server;
            if (closed) return;
            Set<InetAddress> added = addresses();
            added.removeAll(before);
            if (added.size() != 1) return;
            InetAddress ip = added.iterator().next();
            SoftApConfiguration config = reservation.getSoftApConfiguration();
            if (config.getSecurityType() != SoftApConfiguration.SECURITY_TYPE_WPA2_PSK) return;
            server.bind(new InetSocketAddress(ip, 0), 1);
            server.setSoTimeout(35000);
            while (!closed) {
                byte[] key = new byte[32];
                new SecureRandom().nextBytes(key);
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                DataOutputStream out = new DataOutputStream(data);
                out.write(ip.getAddress());
                out.writeShort(server.getLocalPort());
                out.write(key);
                out.writeUTF(config.getSsid());
                out.writeUTF(config.getPassphrase());
                bt.send('W', 0, data.toByteArray(), data.size());
                try (Socket socket = server.accept()) {
                    fast = socket;
                    if (closed) return;
                    if (handover == null) {
                        socket.setSoTimeout(20000);
                        Wire legacy = new Wire(socket, socket.getInputStream(), socket.getOutputStream(), key);
                        legacy.write(Handover.HELLO);
                        new Relay(legacy, this::connect, this::datagram).serve();
                        return;
                    }
                    handover.upgrade(socket, key);
                }
                // Re-offer only after a working link was lost. Each attempt gets a
                // fresh key, even when Android keeps the same hotspot reservation.
                try { Thread.sleep(4000); }
                catch (InterruptedException stopped) { return; }
            }
        } catch (IOException | RuntimeException unavailable) {
            // Wi-Fi is optional. Never tear down the Bluetooth channel here.
        } finally { reservation.close(); }
    }

    @Override public void close() {
        closed = true;
        Relay.drop(listener);
        Relay.drop(fast);
        if (hotspot != null) hotspot.close();
        try { manager.unregisterNetworkCallback(callback); } catch (RuntimeException ignored) {}
    }
}
