package ru.altlinux.phonewake;

import java.io.*;
import java.nio.ByteBuffer;
import java.security.GeneralSecurityException;
import javax.crypto.Cipher;
import javax.crypto.spec.*;

interface Transport extends Closeable {
    void write(byte[] raw) throws IOException;
    byte[] read() throws IOException;
}

/** One physical link. Wi-Fi uses a new GCM key per connection. */
final class Wire implements Transport {
    private final DataInputStream input;
    private final DataOutputStream output;
    private final Closeable link;
    private final byte[] key;
    private long sent, received;

    Wire(Closeable link, InputStream in, OutputStream out, byte[] key) {
        this.link = link;
        this.input = new DataInputStream(in);
        this.output = new DataOutputStream(out);
        this.key = key;
    }

    private byte[] transform(int mode, long seq, byte[] data) throws IOException {
        if (key == null) return data;
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            byte[] nonce = ByteBuffer.allocate(12).putInt(mode == Cipher.ENCRYPT_MODE ? 1 : 0).putLong(seq).array();
            cipher.init(mode, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, nonce));
            return cipher.doFinal(data);
        } catch (GeneralSecurityException error) { throw new IOException(error); }
    }

    public synchronized void write(byte[] raw) throws IOException {
        byte[] packet = transform(Cipher.ENCRYPT_MODE, sent++, raw);
        output.writeShort(packet.length);
        output.write(packet);
        output.flush();
    }

    public byte[] read() throws IOException {
        int n = input.readUnsignedShort();
        if (n < 5 || n > 16421) throw new IOException();
        byte[] packet = new byte[n];
        input.readFully(packet);
        return transform(Cipher.DECRYPT_MODE, received++, packet);
    }

    public void close() throws IOException { link.close(); }
}
