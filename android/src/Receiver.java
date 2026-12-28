package ru.altlinux.phonewake;

import android.app.*;
import android.bluetooth.*;
import android.content.*;
import android.net.TetheringManager;
import android.os.*;
import java.io.*;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

public class Receiver extends Service {
    private static final UUID SERVICE = UUID.fromString("aba2eb4f-2bc6-4f69-8e04-7d667738bdf1");
    private static final String REQUESTS = "hotspot-requests";
    static volatile boolean running;
    static volatile String status = "Приём выключен";
    private final Handler timer = new Handler(Looper.getMainLooper());
    private volatile String peer;
    private volatile BluetoothServerSocket server;
    private volatile BluetoothSocket current;
    private Thread worker;
    private FileInbox files;

    private void checkFiles() {
        if (files == null) return;
        files.checkTimeout();
        timer.postDelayed(this::checkFiles, 10000);
    }
    private long lastRequest = -30000;

    @Override public IBinder onBind(Intent intent) { return null; }

    static int activate(Context context) {
        if (Build.VERSION.SDK_INT >= 36 && SystemHotspot.start(context)) return 'S';
        NotificationManager nm = context.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(REQUESTS, "Запуск модема", NotificationManager.IMPORTANCE_DEFAULT));
        if (!nm.areNotificationsEnabled() || nm.getNotificationChannel(REQUESTS).getImportance() == NotificationManager.IMPORTANCE_NONE)
            return 'D';
        Intent settings = new Intent("android.settings.TETHER_SETTINGS");
        if (settings.resolveActivity(context.getPackageManager()) == null)
            settings = new Intent(android.provider.Settings.ACTION_WIRELESS_SETTINGS);
        PendingIntent open = PendingIntent.getActivity(context, 1, settings,
            PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        nm.notify(2, new Notification.Builder(context, REQUESTS)
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle("Включите точку доступа для ПК")
            .setContentText("Нажмите, чтобы открыть настройки раздачи.")
            .setContentIntent(open).setAutoCancel(true).setTimeoutAfter(35000).build());
        return 'M';
    }

    private Notification notice(String text) {
        status = text;
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, Setup.class), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "listening")
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setContentTitle("Связка").setContentText(text)
            .setContentIntent(open).setOngoing(true).build();
    }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        String address = Boot.selected(this);
        if (address == null || !Boot.permitted(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!address.equals(peer) || !address.equals(Boot.settings(this).getString("internet", null))) close(current);
        peer = address;
        getSystemService(NotificationManager.class).createNotificationChannel(
            new NotificationChannel("listening", "Приём по Bluetooth", NotificationManager.IMPORTANCE_LOW));
        startForeground(1, notice("Разрешён ПК " + address));
        running = true;
        if (worker == null) {
            worker = new Thread(this::listen, "PhoneLink");
            worker.start();
            files = new FileInbox(this);
            files.start();
            checkFiles();
        }
        return START_STICKY;
    }

    private static void close(Closeable c) {
        if (c != null) try { c.close(); } catch (IOException ignored) {}
    }

    private void listen() {
        while (peer != null) {
            try {
                serve();
            } catch (SecurityException denied) {
                stopSelf();
                return;
            } catch (IOException unavailable) {
                if (peer == null) return;
                getSystemService(NotificationManager.class).notify(1, notice("Ожидаем Bluetooth"));
                try { Thread.sleep(15000); }
                catch (InterruptedException stopped) { return; }
            } finally {
                server = null;
            }
        }
    }

    private void serve() throws IOException {
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        try (BluetoothServerSocket listener = adapter.listenUsingRfcommWithServiceRecord("Phone Link", SERVICE)) {
            server = listener;
            if (peer == null) return;
            getSystemService(NotificationManager.class).notify(1, notice("Приём команд Bluetooth включён"));
            while (peer != null) {
                BluetoothSocket client = listener.accept();
                current = client;
                Runnable timeout = () -> close(client);
                timer.postDelayed(timeout, 10000);
                try (BluetoothSocket socket = client) {
                    BluetoothDevice device = socket.getRemoteDevice();
                    String address = device.getAddress();
                    if (!address.equals(peer) || device.getBondState() != BluetoothDevice.BOND_BONDED)
                        continue;
                    InputStream in = socket.getInputStream();
                    int first = in.read();
                    if (first == 'I') {
                        for (byte b : "NET".getBytes(java.nio.charset.StandardCharsets.US_ASCII))
                            if (in.read() != b) throw new IOException();
                        int version = in.read();
                        if ((version < '0' || version > '4') || in.read() != '\n') throw new IOException();
                        if (!address.equals(Boot.selected(this)) || !Boot.permitted(this)
                                || !address.equals(Boot.settings(this).getString("internet", null))) {
                            socket.getOutputStream().write('D');
                            continue;
                        }
                        if (version == '0') {
                            // Read-only, after the very same trust checks as Internet access.
                            socket.getOutputStream().write(PhoneStatus.read(this));
                            socket.getOutputStream().flush();
                            continue;
                        }
                        timer.removeCallbacks(timeout);
                        getSystemService(NotificationManager.class).notify(1, notice("Мобильный интернет для " + address));
                        try (Mobile mobile = new Mobile(this)) {
                            mobile.serve(socket, in, socket.getOutputStream(), version == '2' || version == '4', version >= '3');
                        } catch (RuntimeException unavailable) {
                            // Cellular data may be restricted.
                        } finally {
                            if (peer != null) getSystemService(NotificationManager.class).notify(1, notice("Приём команд Bluetooth включён"));
                        }
                        continue;
                    }
                    if (first != 'P') throw new IOException();
                    for (byte b : "L1:HOTSPOT\n".getBytes(java.nio.charset.StandardCharsets.US_ASCII))
                        if (in.read() != b) throw new IOException("Unexpected request");
                    int reply = 'D';
                    long now = SystemClock.elapsedRealtime();
                    if (address.equals(peer) && now - lastRequest >= 15000) {
                        lastRequest = now;
                        if (address.equals(Boot.selected(this)) && Boot.permitted(this)
                                && address.equals(Boot.settings(this).getString("internet", null)))
                            reply = activate(this);
                    }
                    socket.getOutputStream().write(reply);
                    socket.getOutputStream().flush();
                } catch (IOException ignored) {
                    // A client may leave mid-request. Keep listening for the selected PC.
                } finally {
                    timer.removeCallbacks(timeout);
                    current = null;
                }
            }
        }
    }

    @Override public void onDestroy() {
        peer = null;
        if (files != null) files.close();
        files = null;
        close(current);
        close(server);
        if (worker != null) worker.interrupt();
        running = false;
        status = "Приём выключен";
        FindPhone.stop(this);
        super.onDestroy();
    }

    static class SystemHotspot {
        static boolean start(Context context) {
            try {
                TetheringManager tm = context.getSystemService(TetheringManager.class);
                CountDownLatch done = new CountDownLatch(1);
                AtomicBoolean success = new AtomicBoolean(false);
                TetheringManager.TetheringRequest request =
                    new TetheringManager.TetheringRequest.Builder(TetheringManager.TETHERING_WIFI).build();
                tm.startTethering(request, Runnable::run, new TetheringManager.StartTetheringCallback() {
                    @Override public void onTetheringStarted() { success.set(true); done.countDown(); }
                    @Override public void onTetheringFailed(int error) { done.countDown(); }
                });
                return done.await(5, TimeUnit.SECONDS) && success.get();
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                return false;
            } catch (RuntimeException error) {
                // Android may restrict tethering to privileged callers.
                return false;
            }
        }
    }
}
