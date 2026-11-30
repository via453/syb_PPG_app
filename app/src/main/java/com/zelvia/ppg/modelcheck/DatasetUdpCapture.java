package com.zelvia.ppg.modelcheck;

import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetSocketAddress;
import java.net.SocketException;
import java.net.SocketTimeoutException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** UDP-only dataset receiver. It never initializes or calls an online/offline model. */
final class DatasetUdpCapture implements AutoCloseable {
    interface Listener {
        void onState(String state, String detail);
        void onStats(long ppgSamples, long accSamples, long lastValidMonotonicNs,
                     long parseErrors, long estimatedGapEvents, String sender);
        void onError(String detail, Throwable error);
    }

    private static final long SAMPLE_PERIOD_NS = 10_000_000L;
    private static final long GAP_THRESHOLD_NS = 250_000_000L;
    private final Listener listener;
    private final int port;
    private final DatasetUdpParser parser = new DatasetUdpParser();
    private final DatagramSocket socket;
    private final Thread thread;
    private volatile boolean closed;
    private volatile DatasetCaptureSession session;
    private volatile String sender = "";
    private volatile long ppgSamples, accSamples, lastValidMonotonicNs, estimatedGapEvents;
    private long parseErrorsAtStart;
    private long tickOriginMonotonicNs = Long.MIN_VALUE;
    private long lastTick = -1;
    private long lastValidPacketReceiveNs;

    DatasetUdpCapture(int port, Listener listener) throws IOException {
        this.port = port;
        this.listener = listener;
        DatagramSocket candidate = new DatagramSocket(null);
        try {
            candidate.setReceiveBufferSize(1024 * 1024);
            candidate.setSoTimeout(500);
            candidate.bind(new InetSocketAddress(port));
        } catch (IOException | RuntimeException e) {
            candidate.close();
            throw e;
        }
        socket = candidate;
        thread = new Thread(this::receive, "dataset-udp-" + port);
        thread.start();
        state("监听中", "UDP " + port + "，等待 ESP32 数据");
    }

    synchronized void beginSession(DatasetCaptureSession capture) {
        parser.reset();
        parseErrorsAtStart = parser.errors;
        tickOriginMonotonicNs = Long.MIN_VALUE;
        lastTick = -1;
        lastValidPacketReceiveNs = 0;
        capture.addPreSessionPpgSamples(ppgSamples);
        capture.addPreSessionAccSamples(accSamples);
        session = capture;
        capture.recordEvent(System.nanoTime(), "SESSION_START", "UDP接收器已进入数据集会话");
    }

    synchronized void endSession(DatasetCaptureSession expected) {
        if (session == expected) {
            if (expected != null) expected.recordEvent(System.nanoTime(), "SESSION_END", "UDP接收器已退出数据集会话");
            session = null;
            parser.reset();
            tickOriginMonotonicNs = Long.MIN_VALUE;
            lastTick = -1;
            lastValidPacketReceiveNs = 0;
        }
    }

    boolean hasRecentData(long maxAgeNs) {
        long last = lastValidMonotonicNs;
        return last > 0 && System.nanoTime() - last <= maxAgeNs && ppgSamples > 0;
    }

    long ppgSamples() { return ppgSamples; }
    long accSamples() { return accSamples; }
    long lastValidMonotonicNs() { return lastValidMonotonicNs; }
    long parseErrors() { return parser.errors; }
    long estimatedGapEvents() { return estimatedGapEvents; }
    String sender() { return sender; }
    int port() { return port; }

    private void receive() {
        byte[] buffer = new byte[65507];
        DatagramPacket packet = new DatagramPacket(buffer, buffer.length);
        while (!closed) {
            try {
                packet.setLength(buffer.length);
                socket.receive(packet);
                long nowNs = System.nanoTime();
                long wallMs = System.currentTimeMillis();
                String from = packet.getAddress().getHostAddress();
                synchronized (this) {
                    if (closed) return;
                    if (!sender.isEmpty() && !from.equals(sender)) {
                        if (lastValidMonotonicNs != 0 && nowNs - lastValidMonotonicNs < 3_000_000_000L) continue;
                        String previous = sender;
                        sender = from;
                        parser.reset();
                        DatasetCaptureSession active = session;
                        if (active != null) active.recordEvent(nowNs, "UDP_SENDER_CHANGED", previous + " -> " + from);
                        else resetTimeline();
                    }
                    long beforeErrors = parser.errors;
                    List<double[]> rows = parser.feed(packet.getData(), packet.getOffset(), packet.getLength());
                    long newErrors = parser.errors - beforeErrors;
                    DatasetCaptureSession active = session;
                    if (active != null) active.addParseErrors(newErrors);
                    if (rows.isEmpty()) {
                        if (active != null) active.recordPpgPacket(nowNs, wallMs, from, 0,
                                Arrays.copyOfRange(packet.getData(), packet.getOffset(), packet.getOffset() + packet.getLength()),
                                new DatasetCaptureSession.PpgPoint[0]);
                        continue;
                    }
                    if (sender.isEmpty()) sender = from;
                    long previousPacketNs = lastValidPacketReceiveNs;
                    lastValidPacketReceiveNs = nowNs;
                    lastValidMonotonicNs = nowNs;
                    long beforePpg = ppgSamples;
                    ppgSamples += rows.size();
                    int accCount = 0;
                    for (double[] row : rows) if (row.length == 5) accCount++;
                    accSamples += accCount;
                    List<DatasetCaptureSession.PpgPoint> points = new ArrayList<>(rows.size());
                    if (active != null) {
                        appendRows(active, rows, nowNs, previousPacketNs, points);
                        active.recordPpgPacket(nowNs, wallMs, from, rows.size(),
                                Arrays.copyOfRange(packet.getData(), packet.getOffset(), packet.getOffset() + packet.getLength()),
                                points.toArray(new DatasetCaptureSession.PpgPoint[0]));
                    }
                    if (beforePpg == 0) state("数据流中", "收到 ESP32 PPG/ACC 数据");
                    stats();
                }
            } catch (SocketTimeoutException ignored) {
            } catch (SocketException e) {
                if (!closed) fail("UDP监听中断", e);
            } catch (Throwable e) {
                if (!closed) fail("UDP数据处理失败", e);
            }
        }
    }

    private long appendRows(DatasetCaptureSession active, List<double[]> rows, long receiveNs,
                            long previousPacketNs, List<DatasetCaptureSession.PpgPoint> points) {
        long count = rows.size();
        long missing = 0;
        if (lastTick < 0) {
            tickOriginMonotonicNs = receiveNs - (count - 1) * SAMPLE_PERIOD_NS;
            lastTick = count - 1;
        } else {
            long elapsed = previousPacketNs == 0 ? 0 : receiveNs - previousPacketNs;
            long inferred = Math.round(elapsed / (double) SAMPLE_PERIOD_NS) - count;
            if (inferred > GAP_THRESHOLD_NS / SAMPLE_PERIOD_NS) missing = inferred;
            long firstTick = lastTick + 1 + missing;
            lastTick = firstTick + count - 1;
        }
        if (missing > 0) {
            estimatedGapEvents++;
            active.addEstimatedMissingPpg(missing);
            active.recordEvent(receiveNs, "UDP_GAP", "estimated_missing_ppg_samples=" + missing + "; gap_threshold_ms=250");
        }
        long firstTick = lastTick - count + 1;
        long firstSequence = firstTick;
        for (int i = 0; i < count; i++) {
            long tick = firstTick + i;
            long phoneNs = tickOriginMonotonicNs + tick * SAMPLE_PERIOD_NS;
            double[] row = rows.get(i);
            if (phoneNs < active.startedMonotonicNs) {
                active.addPreSessionPpgSamples(1);
                if (row.length == 5) active.addPreSessionAccSamples(1);
                continue;
            }
            points.add(new DatasetCaptureSession.PpgPoint(phoneNs, tick, row));
        }
        return firstSequence;
    }

    private void resetTimeline() {
        tickOriginMonotonicNs = Long.MIN_VALUE;
        lastTick = -1;
        lastValidPacketReceiveNs = 0;
    }

    private void stats() {
        if (listener != null) listener.onStats(ppgSamples, accSamples, lastValidMonotonicNs,
                parser.errors, estimatedGapEvents, sender);
    }

    private void state(String state, String detail) {
        if (listener != null) listener.onState(state, detail);
    }

    private void fail(String detail, Throwable error) {
        state("监听失败", detail);
        if (listener != null) listener.onError(detail, error);
        close();
    }

    @Override public void close() {
        closed = true;
        socket.close();
        DatasetCaptureSession active = session;
        if (active != null) endSession(active);
        state("已停止", "UDP " + port + " 已关闭");
    }
}
