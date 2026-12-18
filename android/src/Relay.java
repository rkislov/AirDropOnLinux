package ru.altlinux.phonewake;

import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

/** Multiplex TCP streams and connected UDP sockets on a bonded RFCOMM link or its authenticated Wi-Fi companion. */
final class Relay implements Closeable {
    interface Dialer { Socket connect(String host, int port) throws IOException; }
    interface UdpDialer { DatagramSocket connect(String host, int port) throws IOException; }
    interface Status { byte[] read(); }
    Status status;
    private final UdpDialer udp;
    private final Transport link;
    private final Dialer dialer;
    private final ConcurrentMap<Integer,Stream> streams = new ConcurrentHashMap<>();
    private final ExecutorService pool = new ThreadPoolExecutor(0, 144, 30, TimeUnit.SECONDS,
        new SynchronousQueue<>());
    private volatile boolean closed;

    Relay(Transport link, Dialer dialer, UdpDialer udp) {
        this.link = link;
        this.dialer = dialer;
        this.udp = udp;
    }

    void send(int op, int id, byte[] data, int length) throws IOException {
        byte[] raw = ByteBuffer.allocate(5 + length).put((byte)op).putInt(id).put(data, 0, length).array();
        link.write(raw);
    }

    void serve() throws IOException {
        try {
            while (!closed) {
                ByteBuffer frame = ByteBuffer.wrap(link.read());
                if (frame.remaining() < 5) throw new IOException();
                int op = frame.get(), id = frame.getInt();
                byte[] body = new byte[frame.remaining()];
                frame.get(body);
                Stream stream = streams.get(id);
                if (op == 'O' || op == 'U') {
                    if (stream != null || id <= 0 || body.length < 3 || body.length > 255) throw new IOException();
                    if (streams.size() >= 64) { send('X', id, body, 0); continue; }
                    Stream s = new Stream(id);
                    streams.put(id, s);
                    pool.execute(() -> {
                        if (op == 'U') s.datagrams(body);
                        else s.open(body);
                    });
                } else if (op == 'X') {
                    if (stream != null) stream.close();
                } else if (op == 'D') {
                    if (stream == null) continue;
                    try {
                        if (body.length == 0 || !stream.queue.offer(body, 5, TimeUnit.SECONDS)) stream.finish();
                    } catch (InterruptedException stopped) { return; }
                } else if (op == 'P') {
                    if (status != null && id == 0 && body.length == 1 && body[0] == 'T') {
                        byte[] sample = status.read();
                        send('T', 0, sample, sample.length);
                    } else send('P', 0, body, 0);
                } else throw new IOException();
            }
        } finally { close(); }
    }

    static void drop(Closeable item) {
        if (item != null) try { item.close(); } catch (IOException ignored) {}
    }

    @Override public void close() {
        closed = true;
        drop(link);
        for (Stream s : streams.values()) s.close();
        pool.shutdownNow();
    }

    private final class Stream {
        final int id;
        final BlockingQueue<byte[]> queue = new ArrayBlockingQueue<>(64);
        volatile Closeable remote;
        Stream(int id) { this.id = id; }

        void close() {
            streams.remove(id, this);
            drop(remote);
            queue.clear();
            queue.offer(new byte[0]);
        }

        void finish() {
            if (!streams.remove(id, this)) return;
            close();
            try { send('X', id, new byte[0], 0); } catch (IOException error) { Relay.this.close(); }
        }

        void datagrams(byte[] request) {
            String host = new String(request, 2, request.length - 2, StandardCharsets.US_ASCII);
            int port = ByteBuffer.wrap(request).getShort() & 65535;
            try (DatagramSocket socket = udp.connect(host, port)) {
                remote = socket;
                if (closed || streams.get(id) != this) return;
                socket.setSoTimeout(65000);
                send('A', id, request, 0);
                pool.execute(() -> {
                    try {
                        while (true) {
                            byte[] data = queue.take();
                            if (data.length == 0) break;
                            socket.send(new DatagramPacket(data, data.length, socket.getRemoteSocketAddress()));
                        }
                    } catch (IOException | InterruptedException ignored) {
                    } finally { finish(); }
                });
                byte[] data = new byte[16385];
                while (true) {
                    DatagramPacket packet = new DatagramPacket(data, data.length);
                    socket.receive(packet);
                    if (packet.getLength() <= 16384) send('D', id, data, packet.getLength());
                }
            } catch (IOException | RuntimeException ignored) {
            } finally { finish(); }
        }

        void open(byte[] request) {
            String host = new String(request, 2, request.length - 2, StandardCharsets.US_ASCII);
            int port = ByteBuffer.wrap(request).getShort() & 65535;
            try (Socket socket = dialer.connect(host, port)) {
                remote = socket;
                if (closed || streams.get(id) != this) return;
                send('A', id, request, 0);
                pool.execute(() -> {
                    try {
                        OutputStream out = socket.getOutputStream();
                        while (true) {
                            byte[] data = queue.take();
                            if (data.length == 0) break;
                            out.write(data);
                        }
                    } catch (IOException | InterruptedException ignored) {
                    } finally { finish(); }
                });
                InputStream in = socket.getInputStream();
                byte[] data = new byte[16384];
                int n;
                while ((n = in.read(data)) != -1) send('D', id, data, n);
            } catch (IOException | RuntimeException ignored) {
            } finally { finish(); }
        }
    }
}
