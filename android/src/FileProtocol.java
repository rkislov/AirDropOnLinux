package ru.altlinux.phonewake;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

/** PLF1, identical framing in both directions. Sizes may be unknown for content URIs. */
final class FileProtocol {
    static final UUID ANDROID = UUID.fromString("fb1270be-9003-4814-abe1-b11d209570a1");
    static final UUID DESKTOP = UUID.fromString("fb1270be-9003-4814-abe1-b11d209570a2");
    static final long LIMIT = 8L << 30;
    static final int COUNT = 64, CHUNK = 32768, MAGIC = 0x504c4631;

    static final class Entry {
        final String name;
        final long size;
        Entry(String name, long size) throws IOException {
            if (name == null || name.trim().isEmpty() || name.equals(".") || name.equals("..")
                || name.contains("/") || name.contains("\\") || name.getBytes(StandardCharsets.UTF_8).length > 220
                || name.codePoints().anyMatch(c -> Character.isISOControl(c) || Character.getType(c) == Character.FORMAT)
                || size < -1 || size > LIMIT) throw new IOException("Недопустимое имя или размер файла");
            this.name = name;
            this.size = size;
        }
    }

    interface Source { InputStream open(int index) throws IOException; }
    interface Target {
        boolean confirm(List<Entry> files) throws IOException;
        OutputStream create(Entry file) throws IOException;
        void publish() throws IOException;
        void abort();
    }
    interface Progress { void update(Entry file, long bytes); }

    private static MessageDigest sha256() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    static void send(InputStream in, OutputStream out, List<Entry> files, Source source, Progress progress)
            throws IOException {
        if (files.isEmpty() || files.size() > COUNT) throw new IOException("Выберите от 1 до 64 файлов");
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
        byte[] buffer = new byte[CHUNK];
        long total = 0;
        for (int i = 0; i < files.size(); i++) {
            Entry file = files.get(i);
            MessageDigest hash = sha256();
            long done = 0;
            try (InputStream input = source.open(i)) {
                if (input == null) throw new IOException("Не удалось открыть файл");
                int n;
                while ((n = input.read(buffer)) != -1) {
                    if (n == 0) continue;
                    done += n;
                    total += n;
                    if (total > LIMIT || (file.size >= 0 && done > file.size))
                        throw new IOException("Превышен размер файла");
                    wire.writeShort(n);
                    wire.write(buffer, 0, n);
                    hash.update(buffer, 0, n);
                    progress.update(file, done);
                }
            }
            if (file.size >= 0 && done != file.size) throw new IOException("Файл изменился");
            wire.writeShort(0);
            wire.write(hash.digest());
            wire.flush();
            if (in.read() != 'K') throw new IOException("ПК не подтвердил сохранение файла");
        }
    }

    static boolean receive(InputStream in, OutputStream out, Target target, Progress progress) throws IOException {
        DataInputStream wire = new DataInputStream(new BufferedInputStream(in, CHUNK));
        if (wire.readInt() != MAGIC) throw new IOException("Неизвестный формат");
        int count = wire.readUnsignedShort();
        if (count < 1 || count > COUNT) throw new IOException("Неверное число файлов");
        List<Entry> files = new ArrayList<>();
        long sum = 0;
        for (int i = 0; i < count; i++) {
            int length = wire.readUnsignedShort();
            if (length < 1 || length > 220) throw new IOException("Неверная длина имени");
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
        byte[] buffer = new byte[CHUNK];
        long total = 0;
        for (Entry file : files) {
            MessageDigest hash = sha256();
            long done = 0;
            try {
                try (OutputStream dest = target.create(file)) {
                    int n;
                    while ((n = wire.readUnsignedShort()) != 0) {
                        total += n;
                        done += n;
                        if (n > CHUNK || total > LIMIT || (file.size >= 0 && done > file.size))
                            throw new IOException("Превышен размер файла");
                        wire.readFully(buffer, 0, n);
                        hash.update(buffer, 0, n);
                        dest.write(buffer, 0, n);
                        progress.update(file, done);
                    }
                }
                byte[] expected = new byte[32];
                wire.readFully(expected);
                if ((file.size >= 0 && done != file.size) || !MessageDigest.isEqual(hash.digest(), expected))
                    throw new IOException("Проверка размера или SHA-256 не пройдена");
                target.publish();
            } finally { target.abort(); }
            out.write('K');
            out.flush();
        }
        return true;
    }
}
