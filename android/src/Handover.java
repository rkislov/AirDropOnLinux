package ru.altlinux.phonewake;

import java.io.*;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.LinkedHashMap;

/** One ordered, bounded session above both radios. Sequence zero is ACK/heartbeat only. */
final class Handover implements Transport {
    private static final int WINDOW = 64;
    static final byte[] HELLO = {'H', 0, 0, 0, 0};
    private final LinkedHashMap<Long,byte[]> pending = new LinkedHashMap<>();
    private final ArrayDeque<byte[]> inbox = new ArrayDeque<>();
    private long sent, received, confirmed;
    private final Wire bluetooth;
    private Wire wifi;
    private long generation;
    private boolean closed;

    Handover(Wire bluetooth) {
        this.bluetooth = bluetooth;
        new Thread(() -> run(bluetooth), "PhoneLink-BT").start();
    }

    void upgrade(Socket socket, byte[] key) throws IOException {
        socket.setSoTimeout(5000);
        socket.setTcpNoDelay(true);
        Wire wire = new Wire(socket, socket.getInputStream(), socket.getOutputStream(), key);
        wire.write(HELLO);
        if (!Arrays.equals(wire.read(), HELLO)) throw new IOException();
        synchronized (this) {
            if (closed || wifi != null) throw new IOException();
            wifi = wire;
            generation++;
            notifyAll();
        }
        run(wire);
    }

    private void run(Wire wire) {
        new Thread(() -> transmit(wire), "PhoneLink-send").start();
        try {
            while (true) accept(wire, wire.read());
        } catch (IOException | InterruptedException ignored) {
        } finally { detach(wire); }
    }

    private synchronized void accept(Wire wire, byte[] packet) throws IOException, InterruptedException {
        if (packet.length < 16 || packet.length > 16405) throw new IOException();
        ByteBuffer frame = ByteBuffer.wrap(packet);
        long seq = frame.getLong(), ack = frame.getLong();
        if (seq < 0 || ack < 0 || ack > sent || (seq == 0 ? frame.hasRemaining() : frame.remaining() < 5))
            throw new IOException();
        if (ack > confirmed) {
            while (confirmed < ack) pending.remove(++confirmed);
            notifyAll();
        }
        if (seq == 0 || seq <= received) return;
        // A newly selected writer always begins at the oldest unacknowledged
        // frame. Either reader can deliver a duplicate during the overlap.
        if (seq != received + 1) throw new IOException();
        while (inbox.size() >= WINDOW && !closed && received < seq) wait();
        if (closed || (wire != bluetooth && wire != wifi)) throw new IOException();
        if (received >= seq) return;
        inbox.add(Arrays.copyOfRange(packet, 16, packet.length));
        received = seq;
        notifyAll();
    }

    private void transmit(Wire wire) {
        long cursor = 0, epoch = -1, acknowledged = 0, last = 0;
        long interval = wire == bluetooth ? 5000 : 1000;
        try {
            while (true) {
                byte[] packet;
                synchronized (this) {
                    if (closed || (wire != bluetooth && wire != wifi)) return;
                    boolean active = wire == (wifi == null ? bluetooth : wifi);
                    if (epoch != generation) {
                        cursor = confirmed;
                        epoch = generation;
                    }
                    cursor = Math.max(cursor, confirmed);
                    long seq = active && cursor < sent ? ++cursor : 0;
                    long delay = interval - (System.nanoTime() - last) / 1000000;
                    if (seq == 0 && (!active || acknowledged == received) && delay > 0) {
                        wait(delay);
                        continue;
                    }
                    byte[] data = seq == 0 ? new byte[0] : pending.get(seq);
                    acknowledged = received;
                    packet = ByteBuffer.allocate(16 + data.length).putLong(seq).putLong(received).put(data).array();
                }
                // Never hold the session lock across a blocking radio write.
                wire.write(packet);
                last = System.nanoTime();
            }
        } catch (IOException | InterruptedException ignored) {
        } finally { detach(wire); }
    }

    private void detach(Wire wire) {
        if (wire == bluetooth) { close(); return; }
        synchronized (this) {
            if (wifi != wire) return;
            wifi = null;
            generation++;
            notifyAll();
        }
        Relay.drop(wire);
    }

    public synchronized void write(byte[] data) throws IOException {
        try {
            while (!closed && pending.size() >= WINDOW) wait();
        } catch (InterruptedException stopped) { throw new IOException(stopped); }
        if (closed) throw new IOException();
        pending.put(++sent, data);
        notifyAll();
    }

    public synchronized byte[] read() throws IOException {
        try {
            while (!closed && inbox.isEmpty()) wait();
        } catch (InterruptedException stopped) { throw new IOException(stopped); }
        if (closed) throw new IOException();
        notifyAll();
        return inbox.remove();
    }

    public void close() {
        Wire fast;
        synchronized (this) {
            if (closed) return;
            closed = true;
            fast = wifi;
            wifi = null;
            notifyAll();
        }
        Relay.drop(bluetooth);
        Relay.drop(fast);
    }
}
