package ru.altlinux.phonewake;

import java.io.*;
import java.net.*;

/** Substitute loopback for the two radios. Only the test's echo port is reachable. */
public class RelayHarness {
    public static void main(String[] args) throws Exception {
        int target = Integer.parseInt(args[0]);
        try (ServerSocket server = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
            System.out.println(server.getLocalPort());
            try (Socket link = server.accept()) {
                Relay relay = new Relay(link, link.getInputStream(), link.getOutputStream(), (host, port) -> {
                    if (!host.equals("echo.test") || port != target) throw new IOException();
                    return new Socket("127.0.0.1", target);
                }, (host, udpPort) -> {
                    if (!host.equals("127.0.0.1") || udpPort != target) throw new IOException();
                    DatagramSocket udp = new DatagramSocket();
                    udp.connect(InetAddress.getByName(host), udpPort);
                    return udp;
                }, args.length == 2 ? new byte[32] : null);
                try { relay.serve(); } catch (IOException closed) {}
            }
        }
    }
}
