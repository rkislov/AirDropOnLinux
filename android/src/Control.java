package ru.altlinux.phonewake;

import android.bluetooth.*;
import android.content.Context;
import android.os.*;
import java.io.*;
import java.nio.charset.StandardCharsets;

final class Control {
    private static final Handler main = new Handler(Looper.getMainLooper());

    static void pair(Context context, String address, String token) throws Exception {
        BluetoothDevice peer = context.getSystemService(BluetoothManager.class).getAdapter().getRemoteDevice(address);
        if (peer.getBondState() == BluetoothDevice.BOND_NONE && !peer.createBond())
            throw new IOException("Сопряжение отклонено");
        long deadline = SystemClock.elapsedRealtime() + 60000;
        while (peer.getBondState() != BluetoothDevice.BOND_BONDED) {
            Thread.sleep(400);
            if (SystemClock.elapsedRealtime() >= deadline || peer.getBondState() == BluetoothDevice.BOND_NONE)
                throw new IOException("Сопряжение не завершено");
        }
        send(context, address, "SVQ1", token);
    }

    static void send(Context context, String address, String command, String payload) throws Exception {
        BluetoothDevice peer = context.getSystemService(BluetoothManager.class).getAdapter().getRemoteDevice(address);
        byte[] bytes = payload.getBytes(StandardCharsets.UTF_8);
        boolean pairing = "SVQ1".equals(command);
        if (bytes.length > 2048 || peer.getBondState() != BluetoothDevice.BOND_BONDED)
            throw new IOException("Нет сопряжения");
        try (BluetoothSocket socket = peer.createRfcommSocketToServiceRecord(FileProtocol.DESKTOP)) {
            Runnable cancel = () -> { try { socket.close(); } catch (IOException ignored) {} };
            main.postDelayed(cancel, pairing ? 50000 : 6000);
            try {
                socket.connect();
                if (!pairing && !Mirror.allowed(context, address)) throw new IOException("Доступ отозван");
                if ("SVN1".equals(command)) {
                    if (context.getSystemService(android.app.KeyguardManager.class).isDeviceLocked())
                        throw new IOException("Экран заблокирован");
                    if (!address.equals(Boot.settings(context).getString("detail", null)))
                        bytes = payload.substring(0, payload.lastIndexOf(0) + 1).getBytes(StandardCharsets.UTF_8);
                }
                DataOutputStream out = new DataOutputStream(socket.getOutputStream());
                out.writeBytes(command);
                out.writeShort(bytes.length);
                out.write(bytes);
                out.flush();
                if (socket.getInputStream().read() != 'K') throw new IOException("ПК не подтвердил запрос");
            } finally { main.removeCallbacks(cancel); }
        }
    }
}
