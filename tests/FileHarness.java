package ru.altlinux.phonewake;

import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public final class FileHarness {
    public static void main(String[] args) throws Exception {
        Path dir = Paths.get(args[2]);
        try (Socket s = new Socket("127.0.0.1", Integer.parseInt(args[1]))) {
            s.setSoTimeout(5000);
            InetAddress local = args[0].equals("invalid") || args[0].equals("slow") ? null
                    : InetAddress.getByName("127.0.0.1");
            if (args[0].startsWith("send")) {
                List<FileProtocol.Entry> files = Arrays.asList(
                    new FileProtocol.Entry("отчёт 1.bin", -1), new FileProtocol.Entry("empty", 0));
                try { FileProtocol.send(s.getInputStream(), s.getOutputStream(), files,
                    i -> Files.newInputStream(dir.resolve(files.get(i).name)), (file, n, fast) -> {}, local); }
                catch (IOException e) { if (!args[0].equals("send-break")) throw e; }
            } else {
                FileProtocol.Target target = new FileProtocol.Target() {
                    Path pending, dest;
                    public boolean confirm(List<FileProtocol.Entry> files) { return !args[0].equals("reject"); }
                    public OutputStream create(FileProtocol.Entry file) throws IOException {
                        dest = dir.resolve(file.name);
                        pending = Files.createTempFile(dir, "pending", "");
                        return Files.newOutputStream(pending);
                    }
                    public void publish() throws IOException { Files.move(pending, dest); pending = null; }
                    public void abort() { if (pending != null) pending.toFile().delete(); }
                };
                try {
                    FileProtocol.receive(s.getInputStream(), s.getOutputStream(), target, (file, n, fast) -> {
                        if ("break".equals(args[0]) && n > 0) throw new IllegalStateException("disconnect");
                    }, local, dir.resolve("cache").toFile(), "pc");
                    if ("invalid".equals(args[0])) throw new AssertionError("Invalid input accepted");
                } catch (IllegalStateException e) {
                    if (!"break".equals(args[0])) throw e;
                } catch (IOException e) {
                    if (!"invalid".equals(args[0])) throw e;
                }
            }
        }
    }
}
