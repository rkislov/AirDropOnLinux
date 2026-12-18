package ru.altlinux.phonewake;

import java.io.*;
import java.net.*;
import java.security.SecureRandom;
import java.util.*;

/** Bluetooth orders the blocks and acknowledges only complete, authenticated Wi-Fi blocks. */
final class FileLink implements Closeable {
    static final int BLOCK = 512 * 1024, FRAME = 16384;
    private final DataInputStream in;
    private final DataOutputStream out;
    private Wire wifi;
    private Timer watchdog;

    FileLink(InputStream input, OutputStream output) {
        in = new DataInputStream(input);
        out = new DataOutputStream(output);
    }

    interface Hotspot {
        Lease start() throws IOException;
        default Direct direct() { return null; }
    }

    interface Direct extends Closeable {
        String discover(String pc) throws IOException;
        InetAddress connect() throws IOException;
        void close();
    }

    static final class Lease implements Closeable {
        final InetAddress ip;
        final String ssid, password;
        private final Runnable release;

        Lease(InetAddress ip, String ssid, String password, Runnable release) {
            this.ip = ip;
            this.ssid = ssid;
            this.password = password;
            this.release = release;
        }

        public void close() { release.run(); }
    }

    private Lease lease;
    private Direct direct;

    private void signal(int code) throws IOException {
        out.writeByte(code);
        out.flush();
    }

    private void offer(InetAddress local, boolean temporary) throws IOException {
        try (ServerSocket server = new ServerSocket(0, 1, local)) {
            byte[] key = new byte[32];
            new SecureRandom().nextBytes(key);
            server.setSoTimeout(3500);
            ByteArrayOutputStream data = new ByteArrayOutputStream();
            DataOutputStream packet = new DataOutputStream(data);
            packet.write(local.getAddress());
            packet.writeShort(server.getLocalPort());
            packet.write(key);
            if (temporary) {
                if (direct == null) {
                    packet.writeUTF(lease.ssid);
                    packet.writeUTF(lease.password);
                }
                out.writeByte('H');
                out.writeShort(data.size());
            } else out.writeByte('W');
            data.writeTo(out);
            out.flush();
            // The desktop may need several seconds for DHCP. Its TCP connection
            // queues on the listening socket before it signals readiness via BT.
            if (temporary && in.readUnsignedByte() != 'C') return;
            Socket socket = server.accept();
            try {
                socket.setSoTimeout(2500);
                socket.setTcpNoDelay(true);
                Wire candidate = new Wire(socket, socket.getInputStream(), socket.getOutputStream(), key);
                if (!Arrays.equals(candidate.read(), new byte[]{'P','L','F','5','!'}))
                    throw new IOException("Wrong peer");
                socket.setSoTimeout(7000);
                watchdog = new Timer(true);
                wifi = candidate;
            } finally {
                if (wifi == null) socket.close();
            }
        }
    }

    private void tryDirect(Hotspot hotspot) throws IOException {
        try {
            direct = hotspot.direct();
            if (direct == null) return;
            signal('D');
            if (in.readUnsignedByte() != 'Y') return;
            byte[] mac = new byte[17];
            in.readFully(mac);
            String name = direct.discover(new String(mac, java.nio.charset.StandardCharsets.US_ASCII));
            if (name == null || name.trim().isEmpty()) return;
            byte[] utf = name.getBytes(java.nio.charset.StandardCharsets.UTF_8);
            if (utf.length > 128) return;
            out.writeByte('P');
            out.writeByte(utf.length);
            out.write(utf);
            out.flush();
            if (in.readUnsignedByte() != 'Y') return;
            InetAddress ip = direct.connect();
            if (ip != null) offer(ip, true);
        } catch (IOException | RuntimeException unavailable) {
            // Discovery is optional. Continue with the next transport.
        } finally {
            if (!fast()) close();
        }
    }

    void negotiate(InetAddress local, Hotspot hotspot) throws IOException {
        if (local instanceof Inet4Address) {
            try { offer(local, false); }
            catch (IOException | SecurityException unavailable) { close(); }
        }
        if (!fast() && hotspot != null) {
            tryDirect(hotspot);
        }
        if (!fast() && hotspot != null && local == null) {
            signal('T');
            if (in.readUnsignedByte() == 'Y') {
                try {
                    lease = hotspot.start();
                    if (lease != null) offer(lease.ip, true);
                } catch (IOException | RuntimeException unavailable) {
                    // Android may refuse a local hotspot or the interface may disappear.
                } finally {
                    if (!fast()) close();
                }
            }
        }
        signal(fast() ? 'W' : 'B');
    }

    String transport() {
        return !fast() ? "Bluetooth" : direct != null ? "Wi-Fi Direct" : "Wi-Fi";
    }

    boolean fast() { return wifi != null; }

    public void close() {
        if (watchdog != null) watchdog.cancel();
        if (wifi != null) try { wifi.close(); } catch (IOException ignored) {}
        wifi = null;
        if (direct != null) {
            try { direct.close(); } catch (RuntimeException ignored) {}
            direct = null;
        }
        if (lease != null) {
            try { lease.close(); } catch (RuntimeException ignored) {}
            lease = null;
        }
    }

    void send(byte[] data, int length) throws IOException {
        out.writeInt(length);
        if (fast()) {
            out.flush();
            Wire channel = wifi;
            TimerTask deadline = new TimerTask() {
                public void run() { try { channel.close(); } catch (IOException ignored) {} }
            };
            watchdog.schedule(deadline, 10000);
            try {
                for (int i = 0; i < length; i += FRAME)
                    channel.write(Arrays.copyOfRange(data, i, Math.min(i + FRAME, length)));
            } catch (IOException lost) {
                // Only the receiver can decide if the complete block arrived.
            } finally { deadline.cancel(); }
            int reply = in.readUnsignedByte();
            if (reply == 'K') return;
            if (reply != 'F') throw new IOException("Ошибка подтверждения блока");
            close();
        }
        out.write(data, 0, length);
        out.flush();
    }

    void receive(byte[] data, int length) throws IOException {
        if (fast()) {
            int offset = 0;
            try {
                while (offset < length) {
                    byte[] frame = wifi.read();
                    if (frame.length != Math.min(length - offset, FRAME)) throw new IOException();
                    System.arraycopy(frame, 0, data, offset, frame.length);
                    offset += frame.length;
                }
            } catch (IOException lost) { close(); }
            out.writeByte(fast() ? 'K' : 'F');
            out.flush();
            if (fast()) return;
        }
        in.readFully(data, 0, length);
    }
}
