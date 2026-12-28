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
            List<String> lifecycle = new ArrayList<>();
            FileLink.Hotspot hotspot = null;
            if (args[0].contains("hotspot")) {
                if (!args[0].contains("retry")) local = null;
                hotspot = () -> {
                    lifecycle.add("start");
                    if (args[0].contains("denied")) throw new IOException("unavailable");
                    return new FileLink.Lease(InetAddress.getByName("127.0.0.1"), "PL-test", "temp-pass",
                            () -> lifecycle.add("close"));
                };
            }
            if (args[0].contains("p2p")) {
                local = null;
                hotspot = new FileLink.Hotspot() {
                    public FileLink.Lease start() { throw new AssertionError("Unexpected fallback AP"); }
                    public FileLink.Direct direct() {
                        return new FileLink.Direct() {
                            public String discover(String pc) {
                                if (!"02:12:34:56:78:90".equals(pc)) throw new AssertionError(pc);
                                return "Телефон";
                            }
                            public InetAddress connect() throws IOException {
                                lifecycle.add("start");
                                return InetAddress.getByName("127.0.0.1");
                            }
                            public void close() { lifecycle.add("close"); }
                        };
                    }
                };
            }
            if (args[0].equals("library")) {
                Path photo = dir.resolve("photo.jpg");
                FileProtocol.send(s.getInputStream(), s.getOutputStream(),
                        Collections.singletonList(new FileProtocol.Entry("Camera/photo.jpg", Files.size(photo))),
                        i -> Files.newInputStream(photo), (file, n, fast) -> {}, local, null);
                return;
            }
            if (args[0].startsWith("send")) {
                List<FileProtocol.Entry> files = Arrays.asList(
                    new FileProtocol.Entry(args[0].equals("send-tree") ? "папка/подпапка/файл.bin" : "отчёт 1.bin", -1), new FileProtocol.Entry("empty", 0));
                try { FileProtocol.send(s.getInputStream(), s.getOutputStream(), files,
                    i -> Files.newInputStream(dir.resolve(files.get(i).name)), (file, n, fast) -> {}, local, hotspot); }
                catch (IOException e) { if (!args[0].equals("send-break")) throw e; }
            } else {
                FileProtocol.Target target = new FileProtocol.Target() {
                    Path pending, dest;
                    public boolean confirm(List<FileProtocol.Entry> files) { return !args[0].equals("reject"); }
                    public OutputStream create(FileProtocol.Entry file) throws IOException {
                        dest = dir.resolve(file.name);
                        Files.createDirectories(dest.getParent());
                        pending = Files.createTempFile(dir, "pending", "");
                        return Files.newOutputStream(pending);
                    }
                    public void publish() throws IOException { Files.move(pending, dest); pending = null; }
                    public void abort() { if (pending != null) pending.toFile().delete(); }
                };
                try {
                    FileProtocol.receive(s.getInputStream(), s.getOutputStream(), target, (file, n, fast) -> {
                        if ("break".equals(args[0]) && n > 0) throw new IllegalStateException("disconnect");
                    }, local, hotspot, dir.resolve("cache").toFile(), "pc");
                    if ("invalid".equals(args[0])) throw new AssertionError("Invalid input accepted");
                } catch (IllegalStateException e) {
                    if (!"break".equals(args[0])) throw e;
                } catch (IOException e) {
                    if (!"invalid".equals(args[0])) throw e;
                }
            }
            if (hotspot != null && !args[0].contains("p2p")) {
                List<String> expected = args[0].contains("busy") || args[0].contains("retry") ? Collections.emptyList()
                        : args[0].contains("denied") ? Arrays.asList("start") : Arrays.asList("start", "close");
                if (!expected.equals(lifecycle)) throw new AssertionError(lifecycle);
            } else if (args[0].contains("p2p")) {
                List<String> expected = args[0].contains("busy") || args[0].contains("ambiguous")
                        ? Arrays.asList("close") : Arrays.asList("start", "close");
                if (!expected.equals(lifecycle)) throw new AssertionError(lifecycle);
            }
        }
    }
}
