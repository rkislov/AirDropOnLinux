package ru.altlinux.phonewake;

import java.io.*;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

/** PLF5, identical framing in both directions. Sizes may be unknown for content URIs. */
final class FileProtocol {
    static final UUID ANDROID = UUID.fromString("fb1270be-9003-4814-abe1-b11d209570a1");
    static final UUID DESKTOP = UUID.fromString("fb1270be-9003-4814-abe1-b11d209570a2");
    static final long LIMIT = 8L << 30;
    static final int COUNT = 1024, CHUNK = 32768, MAGIC = 0x504c4635;

    static final class Entry {
        final String name;
        final long size;
        Entry(String name, long size) throws IOException {
            if (name == null || name.getBytes(StandardCharsets.UTF_8).length > 1024
                    || size < -1 || size > LIMIT) throw new IOException("Недопустимое имя или размер файла");
            String[] parts = name.split("/", -1);
            if (parts.length > 24 || parts[0].equals(".phone-link-resume")) throw new IOException("Недопустимый путь");
            for (String part : parts) component(part);
            this.name = name;
            this.size = size;
        }
    }

    static String component(String name) throws IOException {
        if (name == null || name.trim().isEmpty() || name.equals(".") || name.equals("..")
                || name.contains("/") || name.contains("\\") || name.getBytes(StandardCharsets.UTF_8).length > 220
                || name.codePoints().anyMatch(c -> Character.isISOControl(c) || Character.getType(c) == Character.FORMAT))
            throw new IOException("Недопустимое имя файла");
        return name;
    }

    interface Source { InputStream open(int index) throws IOException; }
    interface Target {
        boolean confirm(List<Entry> files) throws IOException;
        OutputStream create(Entry file) throws IOException;
        void publish() throws IOException;
        void abort();
    }
    interface Progress { void update(Entry file, long bytes, String transport); }

    private static MessageDigest sha256() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    static void send(InputStream in, OutputStream out, List<Entry> files, Source source, Progress progress, InetAddress address, FileLink.Hotspot hotspot)
            throws IOException {
        if (files.isEmpty() || files.size() > COUNT) throw new IOException("Выберите от 1 до 1024 файлов");
        DataOutputStream wire = new DataOutputStream(new BufferedOutputStream(out, CHUNK));
        wire.writeInt(MAGIC);
        wire.writeShort(files.size());
        long sum = 0;
        for (Entry file : files) {
            sum += Math.max(0, file.size);
            if (sum > LIMIT) throw new IOException("Превышен лимит 8 ГиБ");
            byte[] name = file.name.getBytes(StandardCharsets.UTF_8);
            wire.writeShort(name.length);
            wire.write(name);
            wire.writeLong(file.size);
        }
        wire.flush();
        if (in.read() != 'A') throw new IOException("ПК не подтвердил приём");
        try (FileLink link = new FileLink(in, out)) {
            link.negotiate(address, hotspot);
            DataInputStream control = new DataInputStream(in);
            byte[] buffer = new byte[FileLink.BLOCK];
            long total = 0;
            for (int i = 0; i < files.size(); i++) {
                Entry file = files.get(i);
                long done = control.readLong();
                byte[] expected = new byte[32];
                control.readFully(expected);
                if (done < 0 || done > LIMIT - total) throw new IOException("Недопустимое смещение");
                MessageDigest hash = sha256();
                InputStream input = source.open(i);
                if (input == null) throw new IOException("Не удалось открыть файл");
                try {
                    byte[] prefix = readPrefix(input, done, buffer, hash);
                    if (prefix == null || !MessageDigest.isEqual(prefix, expected)) {
                        input.close();
                        input = source.open(i);
                        if (input == null) throw new IOException("Не удалось открыть файл");
                        hash.reset();
                        done = 0;
                        out.write('Z');
                    } else out.write('R');
                    out.flush();
                    total += done;
                    progress.update(file, done, link.transport());
                    while (true) {
                        // Content providers often return short reads. Batch them so the
                        // Bluetooth acknowledgement does not throttle the Wi-Fi path.
                        int limit = link.fast() ? buffer.length : CHUNK;
                        int n = 0;
                        while (n < limit) {
                            int count = input.read(buffer, n, limit - n);
                            if (count < 0) break;
                            if (count == 0) throw new IOException("Файл недоступен");
                            n += count;
                        }
                        if (n == 0) break;
                        done += n;
                        total += n;
                        if (total > LIMIT || (file.size >= 0 && done > file.size))
                            throw new IOException("Превышен размер файла");
                        link.send(buffer, n);
                        hash.update(buffer, 0, n);
                        progress.update(file, done, link.transport());
                    }
                } finally { if (input != null) input.close(); }
                if (file.size >= 0 && done != file.size) throw new IOException("Файл изменился");
                wire.writeInt(0);
                wire.write(hash.digest());
                wire.flush();
                if (in.read() != 'K') throw new IOException("ПК не подтвердил сохранение файла");
            }
        }
    }

    private static byte[] readPrefix(InputStream src, long count, byte[] buffer, MessageDigest hash)
            throws IOException {
        MessageDigest check = sha256();
        while (count > 0) {
            int n = src.read(buffer, 0, (int)Math.min(buffer.length, count));
            if (n <= 0) return null;
            hash.update(buffer, 0, n);
            check.update(buffer, 0, n);
            count -= n;
        }
        return check.digest();
    }

    static boolean receive(InputStream in, OutputStream out, Target target, Progress progress,
                           InetAddress address, FileLink.Hotspot hotspot, File cache, String peer) throws IOException {
        DataInputStream wire = new DataInputStream(new BufferedInputStream(in, CHUNK));
        if (wire.readInt() != MAGIC) throw new IOException("Неизвестный формат");
        int count = wire.readUnsignedShort();
        if (count < 1 || count > COUNT) throw new IOException("Неверное число файлов");
        List<Entry> files = new ArrayList<>();
        long sum = 0;
        for (int i = 0; i < count; i++) {
            int length = wire.readUnsignedShort();
            if (length < 1 || length > 1024) throw new IOException("Неверная длина имени");
            byte[] raw = new byte[length];
            wire.readFully(raw);
            String name = StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(raw)).toString();
            Entry file = new Entry(name, wire.readLong());
            sum += Math.max(0, file.size);
            if (sum > LIMIT) throw new IOException("Превышен лимит 8 ГиБ");
            files.add(file);
        }
        if (!target.confirm(files)) { out.write('N'); out.flush(); return false; }
        out.write('A');
        out.flush();
        if (!cache.isDirectory() && !cache.mkdirs()) throw new IOException("Каталог докачки недоступен");
        File[] old = cache.listFiles();
        if (old != null) for (File f : old)
            if (f.getName().endsWith(".part") && f.lastModified() < System.currentTimeMillis() - 604800000L)
                f.delete();
        try (FileLink link = new FileLink(wire, out)) {
            link.negotiate(address, hotspot);
            DataOutputStream control = new DataOutputStream(out);
            byte[] buffer = new byte[FileLink.BLOCK];
            long total = 0;
            for (Entry file : files) {
                String id = peer + ":" + file.size + ":" + file.name;
                File part = new File(cache, UUID.nameUUIDFromBytes(id.getBytes(StandardCharsets.UTF_8)) + ".part");
                long done = part.length();
                if (done > LIMIT - total || (file.size >= 0 && done > file.size)) {
                    if (!part.delete()) throw new IOException("Ошибка сброса докачки");
                    done = 0;
                }
                MessageDigest hash = sha256();
                byte[] prefix = sha256().digest();
                if (done > 0) {
                    try (InputStream src = new FileInputStream(part)) {
                        prefix = readPrefix(src, done, buffer, hash);
                        if (prefix == null) throw new IOException("Ошибка чтения фрагмента");
                    }
                }
                control.writeLong(done);
                control.write(prefix);
                control.flush();
                int resume = wire.readUnsignedByte();
                if (resume == 'Z') { done = 0; hash.reset(); }
                else if (resume != 'R') throw new IOException("Ошибка согласования докачки");
                total += done;
                progress.update(file, done, link.transport());
                try (OutputStream dest = new FileOutputStream(part, done != 0)) {
                    while (true) {
                        int n = wire.readInt();
                        if (n == 0) break;
                        total += n;
                        done += n;
                        if (n < 0 || n > buffer.length || total > LIMIT || (file.size >= 0 && done > file.size))
                            throw new IOException("Превышен размер файла");
                        link.receive(buffer, n);
                        hash.update(buffer, 0, n);
                        dest.write(buffer, 0, n);
                        progress.update(file, done, link.transport());
                    }
                }
                byte[] expected = new byte[32];
                wire.readFully(expected);
                if ((file.size >= 0 && done != file.size) || !MessageDigest.isEqual(hash.digest(), expected)) {
                    part.delete();
                    throw new IOException("Проверка размера или SHA-256 не пройдена");
                }
                try {
                    try (InputStream src = new FileInputStream(part); OutputStream dest = target.create(file)) {
                        int n;
                        while ((n = src.read(buffer)) != -1) dest.write(buffer, 0, n);
                    }
                    target.publish();
                    part.delete();
                } finally { target.abort(); }
                out.write('K');
                out.flush();
            }
        }
        return true;
    }
}
