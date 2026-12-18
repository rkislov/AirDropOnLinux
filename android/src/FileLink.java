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

    void negotiate(InetAddress local) throws IOException {
        if (local instanceof Inet4Address) {
            try (ServerSocket server = new ServerSocket(0, 1, local)) {
                byte[] key = new byte[32];
                new SecureRandom().nextBytes(key);
                server.setSoTimeout(3500);
                out.writeByte('W');
                out.write(local.getAddress());
                out.writeShort(server.getLocalPort());
                out.write(key);
                out.flush();
                Socket socket = server.accept();
                try {
                    socket.setSoTimeout(2500);
                    socket.setTcpNoDelay(true);
                    Wire candidate = new Wire(socket, socket.getInputStream(), socket.getOutputStream(), key);
                    if (!Arrays.equals(candidate.read(), new byte[]{'P','L','F','2','!'}))
                        throw new IOException("Wrong peer");
                    socket.setSoTimeout(7000);
                    watchdog = new Timer(true);
                    wifi = candidate;
                } finally {
                    if (wifi == null) socket.close();
                }
            } catch (IOException | SecurityException unavailable) { close(); }
        }
        out.writeByte(wifi == null ? 'B' : 'W');
        out.flush();
    }

    boolean fast() { return wifi != null; }

    public void close() {
        if (watchdog != null) watchdog.cancel();
        if (wifi != null) try { wifi.close(); } catch (IOException ignored) {}
        wifi = null;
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
