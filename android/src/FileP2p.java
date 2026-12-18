package ru.altlinux.phonewake;

import android.content.Context;
import android.net.wifi.WpsInfo;
import android.net.wifi.p2p.*;
import android.os.Looper;
import android.os.SystemClock;
import java.io.IOException;
import java.net.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

/** One transient Wi-Fi Direct group. Never reuse or tear down an existing group. */
final class FileP2p implements FileLink.Direct {
    private static final AtomicBoolean busy = new AtomicBoolean();
    private final Context context;
    private final WifiP2pManager manager;
    private WifiP2pManager.Channel channel;
    private String pc;
    private boolean discovering, connecting, acquired;

    FileP2p(Context context) {
        this.context = context.getApplicationContext();
        manager = context.getSystemService(WifiP2pManager.class);
    }

    private interface Request<T> { void submit(CompletableFuture<T> result); }
    private <T> T waitFor(Request<T> request) throws IOException {
        CompletableFuture<T> result = new CompletableFuture<>();
        request.submit(result);
        try { return result.get(4, TimeUnit.SECONDS); }
        catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
            throw new IOException(stopped);
        } catch (ExecutionException | TimeoutException error) { throw new IOException(error); }
    }

    private interface Action { void run(WifiP2pManager.ActionListener listener); }
    private void runAction(Action action) throws IOException {
        Boolean success = waitFor(result -> action.run(new WifiP2pManager.ActionListener() {
            public void onSuccess() { result.complete(true); }
            public void onFailure(int reason) { result.complete(false); }
        }));
        if (!success) throw new IOException("Wi-Fi Direct недоступен");
    }

    private WifiP2pGroup group() throws IOException {
        return waitFor(f -> manager.requestGroupInfo(channel, f::complete));
    }

    private boolean ourGroup(WifiP2pGroup group) {
        if (group == null || !group.isGroupOwner()) return false;
        for (WifiP2pDevice client : group.getClientList())
            if (pc.equalsIgnoreCase(client.deviceAddress)) return true;
        return false;
    }

    @Override public String discover(String address) throws IOException {
        if (manager == null || !busy.compareAndSet(false, true)) return null;
        acquired = true;
        pc = address;
        channel = manager.initialize(context, Looper.getMainLooper(), null);
        if (channel == null || group() != null) return null;
        runAction(listener -> manager.discoverPeers(channel, listener));
        discovering = true;
        long deadline = SystemClock.elapsedRealtime() + 12000;
        while (SystemClock.elapsedRealtime() < deadline) {
            WifiP2pDeviceList peers = waitFor(f -> manager.requestPeers(channel, f::complete));
            for (WifiP2pDevice peer : peers.getDeviceList()) {
                if (pc.equalsIgnoreCase(peer.deviceAddress) && !peer.isGroupOwner()) {
                    WifiP2pDevice self = waitFor(f -> manager.requestDeviceInfo(channel, f::complete));
                    return self == null ? null : self.deviceName;
                }
            }
            SystemClock.sleep(350);
        }
        return null;
    }

    @Override public InetAddress connect() throws IOException {
        if (group() != null) return null;
        WifiP2pConfig config = new WifiP2pConfig();
        config.deviceAddress = pc;
        config.wps.setup = WpsInfo.PBC;
        config.groupOwnerIntent = 15;
        runAction(listener -> manager.connect(channel, config, listener));
        connecting = true;
        discovering = false;
        long deadline = SystemClock.elapsedRealtime() + 35000;
        while (SystemClock.elapsedRealtime() < deadline) {
            if (ourGroup(group())) {
                WifiP2pInfo info = waitFor(f -> manager.requestConnectionInfo(channel, f::complete));
                if (info.groupFormed && info.isGroupOwner && info.groupOwnerAddress instanceof Inet4Address)
                    return info.groupOwnerAddress;
            }
            SystemClock.sleep(400);
        }
        return null;
    }

    @Override public void close() {
        if (!acquired) return;
        try {
            if (channel != null && discovering) runAction(l -> manager.stopPeerDiscovery(channel, l));
            if (connecting) {
                WifiP2pGroup current = group();
                if (ourGroup(current)) runAction(l -> manager.removeGroup(channel, l));
                else if (current == null) runAction(l -> manager.cancelConnect(channel, l));
            }
        } catch (IOException | RuntimeException ignored) {
            // The framework may already have removed this session.
        } finally {
            try { if (channel != null) channel.close(); }
            finally { acquired = false; busy.set(false); }
        }
    }
}
