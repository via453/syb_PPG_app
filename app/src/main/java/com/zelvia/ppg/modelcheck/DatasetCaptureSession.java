package com.zelvia.ppg.modelcheck;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/** A raw-only, independent archive for one dual-device dataset session. */
final class DatasetCaptureSession implements AutoCloseable {
    static final class PpgPoint {
        final long phoneMonotonicNs;
        final long reconstructedSequence;
        final double red, ir, axG, ayG, azG;
        final boolean accValid;

        PpgPoint(long phoneMonotonicNs, long reconstructedSequence, double[] row) {
            this.phoneMonotonicNs = phoneMonotonicNs;
            this.reconstructedSequence = reconstructedSequence;
            red = row[0];
            ir = row[1];
            accValid = row.length == 5;
            axG = accValid ? row[2] / 1000.0 : Double.NaN;
            ayG = accValid ? row[3] / 1000.0 : Double.NaN;
            azG = accValid ? row[4] / 1000.0 : Double.NaN;
        }
    }

    private static final int TYPE_PPG_PACKET = 1;
    private static final int TYPE_ECG = 2;
    private static final int TYPE_HR = 3;
    private static final int TYPE_EVENT = 4;
    private static final int QUEUE_CAPACITY = 65536;

    private static final class Item {
        final int type;
        final long phoneNs, wallMs, sequence, deviceNs, packetIndex, rawOffset;
        final int sampleRate, bpm, parsedSamples;
        final float ecgUv;
        final int[] rrMs;
        final byte[] packet;
        final PpgPoint[] ppg;
        final String sender, eventType, detail;

        private Item(int type, long phoneNs, long wallMs, long sequence, long deviceNs,
                     long packetIndex, long rawOffset, int sampleRate, int bpm, int parsedSamples, float ecgUv,
                     int[] rrMs, byte[] packet, PpgPoint[] ppg, String sender,
                     String eventType, String detail) {
            this.type = type; this.phoneNs = phoneNs; this.wallMs = wallMs;
            this.sequence = sequence; this.deviceNs = deviceNs;
            this.packetIndex = packetIndex; this.rawOffset = rawOffset;
            this.sampleRate = sampleRate; this.bpm = bpm; this.parsedSamples=parsedSamples; this.ecgUv = ecgUv;
            this.rrMs = rrMs; this.packet = packet; this.ppg = ppg;
            this.sender = sender; this.eventType = eventType; this.detail = detail;
        }
        static Item ppg(long receivedNs, long receivedWallMs, String sender, int parsedSamples,
                        long packetIndex, long rawOffset, byte[] packet, PpgPoint[] points) {
            return new Item(TYPE_PPG_PACKET, receivedNs, receivedWallMs, 0, 0,
                    packetIndex, rawOffset, 0, 0, parsedSamples, 0, null, packet, points, sender, null, null);
        }
        static Item ecg(long phoneNs, long sequence, long deviceNs, float uv, int sampleRate) {
            return new Item(TYPE_ECG, phoneNs, 0, sequence, deviceNs,
                    0, 0, sampleRate, 0, 0, uv, null, null, null, null, null, null);
        }
        static Item hr(long phoneNs, long sequence, int bpm, int[] rrMs) {
            return new Item(TYPE_HR, phoneNs, 0, sequence, 0,
                    0, 0, 0, bpm, 0, 0, rrMs == null ? new int[0] : rrMs.clone(), null, null, null, null, null);
        }
        static Item event(long phoneNs, String eventType, String detail) {
            return new Item(TYPE_EVENT, phoneNs, 0, 0, 0,
                    0, 0, 0, 0, 0, 0, null, null, null, null, eventType, detail);
        }
    }

    final File directory;
    final String recordingId;
    final String activity;
    final long startedMonotonicNs;
    final long startedEpochMs;

    private final String appVersion;
    private final String polarDeviceId;
    private final ArrayBlockingQueue<Item> queue = new ArrayBlockingQueue<>(QUEUE_CAPACITY);
    private final Object gate = new Object();
    private final AtomicLong ppgSamples = new AtomicLong();
    private final AtomicLong accSamples = new AtomicLong();
    private final AtomicLong ecgSamples = new AtomicLong();
    private final AtomicLong hrSamples = new AtomicLong();
    private final AtomicLong rrIntervals = new AtomicLong();
    private final AtomicLong udpPackets = new AtomicLong();
    private final AtomicLong parseErrors = new AtomicLong();
    private final AtomicLong preSessionPpgSamples = new AtomicLong();
    private final AtomicLong preSessionAccSamples = new AtomicLong();
    private final AtomicLong estimatedMissingPpg = new AtomicLong();
    private final AtomicLong gapEvents = new AtomicLong();
    private final AtomicLong bleDisconnects = new AtomicLong();
    private final AtomicLong queueDrops = new AtomicLong();
    private final AtomicLong rawBytes = new AtomicLong();
    private long nextPacketIndex;
    private final Thread writerThread;
    private volatile boolean accepting = true;
    private volatile IOException writerError;
    private volatile long lastWriteErrorCount;

    private DatasetCaptureSession(File root, String activity, String polarDeviceId,
                                  String appVersion) throws IOException {
        this.activity = activity == null ? "未标注" : activity;
        this.polarDeviceId = polarDeviceId == null ? "" : polarDeviceId;
        this.appVersion = appVersion == null ? "unknown" : appVersion;
        recordingId = UUID.randomUUID().toString();
        directory = new File(root, recordingId);
        if (!directory.mkdirs()) throw new IOException("无法创建数据集目录");
        startedMonotonicNs = System.nanoTime();
        startedEpochMs = System.currentTimeMillis();
        createFile("esp32_ppg_acc.csv", "session_time_s,esp_device_time_ms,phone_monotonic_ns,ppg_red,ppg_ir,acc_x_g,acc_y_g,acc_z_g,reconstructed_sample_index,valid,acc_valid\n");
        createFile("polar_ecg.csv", "session_time_s,polar_device_time_ns,phone_monotonic_ns,ecg_uv,sequence,sample_rate_hz,valid\n");
        createFile("polar_hr_rr.csv", "session_time_s,phone_monotonic_ns,heart_rate_bpm,rr_ms,sequence,rr_index,valid\n");
        createFile("events.csv", "session_time_s,phone_monotonic_ns,event_type,detail\n");
        createFile("esp32_packets.csv", "packet,received_epoch_ms,received_monotonic_ns,sender,raw_offset,byte_length,parsed_samples,reconstructed_sequence_start\n");
        writeSession("RECORDING", 0, "");
        writerThread = new Thread(this::writeLoop, "dataset-file-writer");
        writerThread.start();
    }

    static DatasetCaptureSession create(File root, String activity, String polarDeviceId,
                                        String appVersion) throws IOException {
        if (!root.exists() && !root.mkdirs()) throw new IOException("无法创建数据集存储目录");
        return new DatasetCaptureSession(root, activity, polarDeviceId, appVersion);
    }

    long elapsedNs(long phoneMonotonicNs) { return phoneMonotonicNs - startedMonotonicNs; }
    double sessionSeconds(long phoneMonotonicNs) { return elapsedNs(phoneMonotonicNs) / 1_000_000_000.0; }

    void recordPpgPacket(long receivedNs, long receivedWallMs, String sender, int parsedSamples,
                         byte[] packet, PpgPoint[] points) {
        synchronized (gate) {
            if (!accepting) return;
            long packetIndex = nextPacketIndex;
            long offset = rawBytes.get();
            Item item = Item.ppg(receivedNs, receivedWallMs, sender, parsedSamples, packetIndex, offset,
                    packet.clone(), points.clone());
            if (!queue.offer(item)) { queueDrops.incrementAndGet(); return; }
            nextPacketIndex++;
            udpPackets.incrementAndGet();
            rawBytes.addAndGet(packet.length);
            ppgSamples.addAndGet(points.length);
            for (PpgPoint point : points) if (point.accValid) accSamples.incrementAndGet();
        }
    }

    void recordEcg(long phoneNs, long sequence, long deviceNs, float uv, int sampleRate) {
        if (!Float.isFinite(uv)) { parseErrors.incrementAndGet(); return; }
        if (enqueue(Item.ecg(phoneNs, sequence, deviceNs, uv, sampleRate))) ecgSamples.incrementAndGet();
    }

    void recordHr(long phoneNs, long sequence, int bpm, int[] rrMs) {
        if (bpm < 0 || bpm > 255) { parseErrors.incrementAndGet(); return; }
        int[] values = rrMs == null ? new int[0] : rrMs.clone();
        if (enqueue(Item.hr(phoneNs, sequence, bpm, values))) {
            hrSamples.incrementAndGet();
            rrIntervals.addAndGet(values.length);
        }
    }

    void recordEvent(long phoneNs, String type, String detail) {
        if ("BLE_DISCONNECTED".equals(type)) bleDisconnects.incrementAndGet();
        if ("UDP_GAP".equals(type)) gapEvents.incrementAndGet();
        enqueue(Item.event(phoneNs, type, detail));
    }

    void addParseErrors(long n) { if (n > 0) parseErrors.addAndGet(n); }
    void addPreSessionPpgSamples(long n) { if (n > 0) preSessionPpgSamples.addAndGet(n); }
    void addPreSessionAccSamples(long n) { if (n > 0) preSessionAccSamples.addAndGet(n); }
    void addEstimatedMissingPpg(long n) { if (n > 0) estimatedMissingPpg.addAndGet(n); }

    private boolean enqueue(Item item) {
        synchronized (gate) {
            if (!accepting) return false;
            if (!queue.offer(item)) { queueDrops.incrementAndGet(); return false; }
            return true;
        }
    }

    private void createFile(String name, String header) throws IOException {
        File file = new File(directory, name);
        try (OutputStreamWriter writer = new OutputStreamWriter(new FileOutputStream(file), StandardCharsets.UTF_8)) {
            writer.write(header);
        }
    }

    private void writeLoop() {
        try (BufferedWriter ppg = writer("esp32_ppg_acc.csv");
             BufferedWriter ecg = writer("polar_ecg.csv");
             BufferedWriter hr = writer("polar_hr_rr.csv");
             BufferedWriter events = writer("events.csv");
             BufferedWriter packets = writer("esp32_packets.csv");
             BufferedOutputStream raw = new BufferedOutputStream(new FileOutputStream(new File(directory, "esp32_raw.bin")), 65536)) {
            long lastFlush = System.nanoTime();
            while (accepting || !queue.isEmpty()) {
                Item item = queue.poll(250, TimeUnit.MILLISECONDS);
                if (item != null) writeItem(item, ppg, ecg, hr, events, packets, raw);
                long now = System.nanoTime();
                if (now - lastFlush >= 1_000_000_000L) {
                    flush(ppg, ecg, hr, events, packets, raw);
                    if (now - lastWriteErrorCount >= 5_000_000_000L) {
                        double elapsed = Math.max(0, System.nanoTime() - startedMonotonicNs) / 1_000_000_000.0;
                        writeSession("RECORDING", 0, String.format(Locale.ROOT, "%.9f", elapsed));
                        lastWriteErrorCount = now;
                    }
                    lastFlush = now;
                }
            }
            flush(ppg, ecg, hr, events, packets, raw);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            writerError = new IOException("数据集写入线程被中断", e);
        } catch (IOException e) {
            writerError = e;
        }
    }

    private BufferedWriter writer(String name) throws IOException {
        return new BufferedWriter(new OutputStreamWriter(new FileOutputStream(new File(directory, name), true), StandardCharsets.UTF_8), 32768);
    }

    private void writeItem(Item item, BufferedWriter ppg, BufferedWriter ecg,
                           BufferedWriter hr, BufferedWriter events, BufferedWriter packets,
                           BufferedOutputStream raw) throws IOException {
        if (item.type == TYPE_PPG_PACKET) {
            raw.write(item.packet);
            packets.write(item.packetIndex + "," + item.wallMs + "," + item.phoneNs + "," + csv(item.sender) + "," + item.rawOffset + "," + item.packet.length + "," + item.parsedSamples + "," + (item.ppg.length == 0 ? "" : item.ppg[0].reconstructedSequence) + "\n");
            for (PpgPoint point : item.ppg) {
                ppg.write(formatSeconds(sessionSeconds(point.phoneMonotonicNs)) + ",," + point.phoneMonotonicNs + "," + number(point.red) + "," + number(point.ir) + "," + nullable(point.axG) + "," + nullable(point.ayG) + "," + nullable(point.azG) + "," + point.reconstructedSequence + ",1," + (point.accValid ? "1" : "0") + "\n");
            }
        } else if (item.type == TYPE_ECG) {
            ecg.write(formatSeconds(sessionSeconds(item.phoneNs)) + "," + item.deviceNs + "," + item.phoneNs + "," + number(item.ecgUv) + "," + item.sequence + "," + item.sampleRate + ",1\n");
        } else if (item.type == TYPE_HR) {
            int valid = item.bpm > 0 && item.bpm <= 255 ? 1 : 0;
            if (item.rrMs.length == 0) {
                hr.write(formatSeconds(sessionSeconds(item.phoneNs)) + "," + item.phoneNs + "," + item.bpm + ",," + item.sequence + ",," + valid + "\n");
            } else {
                for (int i = 0; i < item.rrMs.length; i++) {
                    hr.write(formatSeconds(sessionSeconds(item.phoneNs)) + "," + item.phoneNs + "," + item.bpm + "," + item.rrMs[i] + "," + item.sequence + "," + i + "," + valid + "\n");
                }
            }
        } else if (item.type == TYPE_EVENT) {
            events.write(formatSeconds(sessionSeconds(item.phoneNs)) + "," + item.phoneNs + "," + csv(item.eventType) + "," + csv(item.detail) + "\n");
        }
    }

    private static void flush(BufferedWriter ppg, BufferedWriter ecg, BufferedWriter hr,
                              BufferedWriter events, BufferedWriter packets,
                              BufferedOutputStream raw) throws IOException {
        ppg.flush(); ecg.flush(); hr.flush(); events.flush(); packets.flush(); raw.flush();
    }

    private static String formatSeconds(double value) { return String.format(Locale.ROOT, "%.9f", value); }
    private static String number(double value) { return String.format(Locale.ROOT, "%.6f", value); }
    private static String nullable(double value) { return Double.isFinite(value) ? number(value) : ""; }
    private static String csv(String value) {
        String text = value == null ? "" : value;
        return "\"" + text.replace("\"", "\"\"") + "\"";
    }

    File finish(String finalState, long endedMonotonicNs, long endedEpochMs) throws IOException {
        synchronized (gate) { accepting = false; }
        try { writerThread.join(30000); }
        catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new IOException("等待数据文件写入完成时被中断", e); }
        if (writerThread.isAlive()) throw new IOException("数据文件仍在写入；归档保留在手机中，请稍后重试");
        double duration = Math.max(0, endedMonotonicNs - startedMonotonicNs) / 1_000_000_000.0;
        writeSession(writerError == null ? finalState : "ERROR", endedEpochMs, String.format(Locale.ROOT, "%.9f", duration));
        if (writerError != null) throw new IOException("数据集写入失败；归档保留在手机中", writerError);
        return directory;
    }

    private synchronized void writeSession(String state, long endedEpochMs, String duration) throws IOException {
        try {
            JSONObject root = new JSONObject();
            root.put("schema_version", 1);
            root.put("recording_id", recordingId);
            root.put("state", state);
            root.put("activity", activity);
            root.put("started_at_epoch_ms", startedEpochMs);
            root.put("started_monotonic_ns", startedMonotonicNs);
            root.put("ended_at_epoch_ms", endedEpochMs == 0 ? JSONObject.NULL : endedEpochMs);
            root.put("duration_seconds", duration.isEmpty() ? JSONObject.NULL : Double.parseDouble(duration));
            root.put("app_version", appVersion);
            root.put("polar_device_id", polarDeviceId);
            root.put("polar_ecg_sample_rate_hz", 130);
            root.put("polar_ecg_unit", "uV");
            root.put("polar_hr_unit", "bpm");
            root.put("polar_rr_unit", "ms");
            root.put("esp32_protocol", "PPG:red_ac,ir_ac,ax_mg,ay_mg,az_mg");
            root.put("esp32_nominal_sample_rate_hz", 100);
            root.put("esp32_device_timestamp_available", false);
            root.put("esp32_device_sequence_available", false);
            root.put("esp32_time_axis_method", "phone_monotonic_receive_time_with_nominal_100hz_reconstructed_sequence");
            root.put("alignment_quality", "estimated");
            root.put("alignment_note", "ESP32 firmware packet has no device timestamp or sequence; PPG sample times are reconstructed from phone UDP arrival times and nominal 100 Hz. Short packet loss, reordering, and transport jitter cannot be distinguished precisely. No samples are interpolated.");
            JSONObject stats = new JSONObject();
            stats.put("esp32_ppg_samples", ppgSamples.get());
            stats.put("esp32_acc_samples", accSamples.get());
            stats.put("polar_ecg_samples", ecgSamples.get());
            stats.put("polar_hr_samples", hrSamples.get());
            stats.put("polar_rr_intervals", rrIntervals.get());
            stats.put("esp32_udp_packets", udpPackets.get());
            stats.put("esp32_parse_errors", parseErrors.get());
            stats.put("ppg_samples_before_session_start", preSessionPpgSamples.get());
            stats.put("acc_samples_before_session_start", preSessionAccSamples.get());
            stats.put("estimated_missing_ppg_samples", estimatedMissingPpg.get());
            stats.put("estimated_udp_gap_events", gapEvents.get());
            stats.put("ble_disconnects", bleDisconnects.get());
            stats.put("writer_queue_drops", queueDrops.get());
            stats.put("raw_udp_bytes", rawBytes.get());
            root.put("stats", stats);
            root.put("capture_files", new JSONArray().put("esp32_ppg_acc.csv").put("polar_ecg.csv").put("polar_hr_rr.csv").put("events.csv").put("esp32_packets.csv").put("esp32_raw.bin"));
            File tmp = new File(directory, "session.json.tmp");
            Files.write(tmp.toPath(), root.toString(2).getBytes(StandardCharsets.UTF_8));
            Files.move(tmp.toPath(), new File(directory, "session.json").toPath(), StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) { throw e; }
        catch (Exception e) { throw new IOException("无法写入数据集元信息", e); }
    }

    @Override public void close() throws IOException {
        if (accepting) finish("INTERRUPTED", System.nanoTime(), System.currentTimeMillis());
    }

    boolean isAccepting() { return accepting; }
    long ppgCount() { return ppgSamples.get(); }
    long accCount() { return accSamples.get(); }
    long ecgCount() { return ecgSamples.get(); }
    long hrCount() { return hrSamples.get(); }
    long gapCount() { return gapEvents.get(); }
    long dropCount() { return queueDrops.get(); }
    String writerError() { return writerError == null ? "" : writerError.getMessage(); }
}
