package com.zelvia.ppg.modelcheck;
import java.net.*;

/** Real UDP sockets, two Activity-like owners, and a delayed old-owner close. */
public class UdpOwnershipCheck {
    public static void main(String[] args) throws Exception {
        int port;
        try (DatagramSocket probe = new DatagramSocket(0)) { port = probe.getLocalPort(); }
        UdpCapture old = new UdpCapture(port, points -> {});
        UdpCapture current = new UdpCapture(port, points -> {});
        old.close();
        try (DatagramSocket sender = new DatagramSocket()) {
            byte[] data = "PPG:1,2,0,0,1000\n".getBytes();
            sender.send(new DatagramPacket(data, data.length, InetAddress.getLoopbackAddress(), port));
            long deadline = System.nanoTime() + 2_000_000_000L;
            while (current.lastValidNanos == 0 && System.nanoTime() < deadline) Thread.sleep(5);
            if (current.lastValidNanos == 0) throw new AssertionError("Replacement listener did not receive");
        } finally { current.close(); }
        try (DatagramSocket released = new DatagramSocket(port)) {}
        try (DatagramSocket external = new DatagramSocket(port)) {
            try { new UdpCapture(port, points -> {}); throw new AssertionError("External owner must not be shared"); }
            catch (BindException expected) {}
        }
        try (UdpCapture retry = new UdpCapture(port, points -> {})) {}
        System.out.println("PASS: replacement, delayed close, receive, release, external conflict and retry");
    }
}
