package com.zelvia.ppg.modelcheck;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** Lists dataset-only archives and exports raw data without invoking any model. */
final class DatasetExporter {
    private static final String[] CSV_FILES = {
            "esp32_ppg_acc.csv", "polar_ecg.csv", "polar_hr_rr.csv",
            "events.csv", "esp32_packets.csv"
    };

    private DatasetExporter() {}

    static List<File> list(File root) {
        List<File> result = new ArrayList<>();
        File[] dirs = root.listFiles(File::isDirectory);
        if (dirs != null) for (File dir : dirs) {
            File session = new File(dir, "session.json");
            if (session.isFile()) {
                try { if (readSession(dir).optInt("schema_version", 0) == 1) result.add(dir); }
                catch (Exception ignored) {}
            }
        }
        result.sort(Comparator.comparingLong(DatasetExporter::createdAt).reversed());
        return result;
    }

    static JSONObject readSession(File dir) throws Exception {
        byte[] bytes = Files.readAllBytes(new File(dir, "session.json").toPath());
        return new JSONObject(new String(bytes, StandardCharsets.UTF_8));
    }

    static int recoverInterrupted(File root) {
        int recovered = 0;
        File[] dirs = root.listFiles(File::isDirectory);
        if (dirs == null) return recovered;
        for (File dir : dirs) {
            File sessionFile = new File(dir, "session.json");
            if (!sessionFile.isFile()) continue;
            try {
                JSONObject session = readSession(dir);
                if (session.optInt("schema_version", 0) != 1 || !"RECORDING".equals(session.optString("state"))) continue;
                session.put("state", "INTERRUPTED");
                session.put("recovered_after_process_exit", true);
                session.put("ended_at_epoch_ms", System.currentTimeMillis());
                session.put("recovery_note", "App did not finish this session normally; available flushed samples are preserved.");
                File tmp = new File(dir, "session.json.tmp");
                Files.write(tmp.toPath(), session.toString(2).getBytes(StandardCharsets.UTF_8));
                Files.move(tmp.toPath(), sessionFile.toPath(), StandardCopyOption.REPLACE_EXISTING);
                recovered++;
            } catch (Exception ignored) {}
        }
        return recovered;
    }

    static void exportZip(File archive, OutputStream destination) throws IOException {
        if (!archive.isDirectory()) throw new IOException("数据集记录不存在");
        ZipOutputStream zip = new ZipOutputStream(destination, StandardCharsets.UTF_8);
        byte[] buffer = new byte[32768];
        try {
            for (String name : CSV_FILES) addFile(zip, archive, name, buffer);
            addFile(zip, archive, "esp32_raw.bin", buffer);
            addFile(zip, archive, "session.json", buffer);
            zip.finish();
            zip.flush();
        } catch (IOException e) {
            try { zip.closeEntry(); } catch (IOException ignored) {}
            throw e;
        }
    }

    private static void addFile(ZipOutputStream zip, File root, String name, byte[] buffer) throws IOException {
        File file = new File(root, name);
        if (!file.isFile()) throw new IOException("数据集文件缺失：" + name);
        zip.putNextEntry(new ZipEntry(name));
        try (BufferedInputStream in = new BufferedInputStream(new FileInputStream(file))) {
            int count;
            while ((count = in.read(buffer)) != -1) zip.write(buffer, 0, count);
        }
        zip.closeEntry();
    }

    private static long createdAt(File dir) {
        try { return readSession(dir).optLong("started_at_epoch_ms", dir.lastModified()); }
        catch (Exception e) { return dir.lastModified(); }
    }
}
