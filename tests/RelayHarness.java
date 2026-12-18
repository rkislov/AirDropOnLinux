package ru.altlinux.phonewake;

import java.io.*;
import java.net.*;
import java.util.Arrays;

/** Two loopback listeners substitute for the radios. Only the echo port is reachable. */
public class RelayHarness {
    public static void main(String[] args) throws Exception {
        int target = Integer.parseInt(args[0]);
        InetAddress local = InetAddress.getByName("127.0.0.1");
        try (ServerSocket server = new ServerSocket(0, 1, local);
             ServerSocket wifi = new ServerSocket(0, 1, local)) {
            System.out.println(server.getLocalPort() + " " + wifi.getLocalPort());
            try (Socket link = server.accept()) {
                Wire wire = new Wire(link, link.getInputStream(), link.getOutputStream(), null);
                Handover transport = new Handover(wire);
                Thread upgrades = new Thread(() -> {
                    for (int attempt = 1; !wifi.isClosed(); attempt++) {
                        try (Socket fast = wifi.accept()) {
                            byte[] key = new byte[32];
                            Arrays.fill(key, (byte)attempt);
                            transport.upgrade(fast, key);
                        } catch (IOException ignored) {}
                    }
                });
                upgrades.setDaemon(true);
                upgrades.start();
                Relay relay = new Relay(transport, (host, port) -> {
                    if (!host.equals("echo.test") || port != target) throw new IOException();
                    return new Socket(local, target);
                }, (host, port) -> {
                    if (!host.equals("127.0.0.1") || port != target) throw new IOException();
                    DatagramSocket udp = new DatagramSocket();
                    udp.connect(local, target);
                    return udp;
                });
                try { relay.serve(); } catch (IOException closed) {}
            }
        }
    }
}
