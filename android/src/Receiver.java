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
    static volatile String status = "Приём выключен";
    private final Handler timer = new Handler(Looper.getMainLooper());
    private volatile String peer;
    private volatile BluetoothServerSocket server;
    private volatile BluetoothSocket current;
    private Thread worker;
    private long lastRequest = -30000;

    @Override public IBinder onBind(Intent intent) { return null; }

    static boolean trigger(Context context) {
        NotificationManager nm = context.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(REQUESTS, "Запуск модема", NotificationManager.IMPORTANCE_DEFAULT));
        if (!nm.areNotificationsEnabled() || nm.getNotificationChannel(REQUESTS).getImportance() == NotificationManager.IMPORTANCE_NONE)
            return false;
        nm.cancel(2);
        nm.notify(2, new Notification.Builder(context, REQUESTS)
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle("PL_HOTSPOT_ON").setContentText("PL_HOTSPOT_ON")
            .setTimeoutAfter(30000).build());
        return true;
    }

    static boolean direct(Context context) {
        return context.getSharedPreferences("mode", MODE_PRIVATE).getBoolean("direct", false);
    }

    static int activate(Context context) {
        if (direct(context)) {
            if (!Bridge.permitted()) return 'B';
            return Bridge.start(context) ? 'S' : 'F';
        }
        if (Build.VERSION.SDK_INT >= 36 && SystemHotspot.start(context)) return 'S';
        return trigger(context) ? 'N' : 'D';
    }

    private Notification notice(String text) {
        status = text;
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, Setup.class), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "listening")
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setContentTitle("Phone Link Модем").setContentText(text)
            .setContentIntent(open).setOngoing(true).build();
    }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        String address = intent.getStringExtra("peer");
        if (!BluetoothAdapter.checkBluetoothAddress(address)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        peer = address;
        getSystemService(NotificationManager.class).createNotificationChannel(
            new NotificationChannel("listening", "Приём по Bluetooth", NotificationManager.IMPORTANCE_LOW));
        startForeground(1, notice("Разрешён ПК " + address));
        if (worker == null) {
            worker = new Thread(this::listen, "PhoneLink");
            worker.start();
        }
        return START_NOT_STICKY;
    }

    private static void close(Closeable c) {
        if (c != null) try { c.close(); } catch (IOException ignored) {}
    }

    private void listen() {
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        try (BluetoothServerSocket listener = adapter.listenUsingRfcommWithServiceRecord("Phone Link", SERVICE)) {
            server = listener;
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
                    for (byte b : "PL1:HOTSPOT\n".getBytes(java.nio.charset.StandardCharsets.US_ASCII))
                        if (in.read() != b) throw new IOException("Unexpected request");
                    int reply = 'D';
                    long now = SystemClock.elapsedRealtime();
                    if (address.equals(peer) && now - lastRequest >= 15000) {
                        lastRequest = now;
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
        } catch (IOException | SecurityException error) {
            if (peer != null) {
                status = "Bluetooth недоступен. Включите его и выберите ПК заново.";
                stopSelf();
            }
        }
    }

    @Override public void onDestroy() {
        peer = null;
        close(current);
        close(server);
        if (worker != null) worker.interrupt();
        if (status.startsWith("Разрешён")) status = "Приём выключен";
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
