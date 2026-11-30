package com.zelvia.ppg.modelcheck;

import java.io.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.format.DateTimeFormatter;
import java.util.*;

/** Converts one complete, gap-free hardware capture into the app's importable CSV schema. */
public final class RawCsvExporter {
    private RawCsvExporter() {}

    public static long export(File samples, File destination) throws IOException {
        long count = 0, previousTick = -1;
        double fs = 100;
        File metadata = new File(samples.getParentFile(), "capture.json");
        if (metadata.isFile()) {
            String json = new String(java.nio.file.Files.readAllBytes(metadata.toPath()), StandardCharsets.UTF_8);
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("\"fs\"\\s*:\\s*(50|100)(?![0-9])").matcher(json);
            if (m.find()) fs = Double.parseDouble(m.group(1));
        }
        try (BufferedReader in = new BufferedReader(new InputStreamReader(new FileInputStream(samples), StandardCharsets.UTF_8));
             BufferedWriter out = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(destination), StandardCharsets.UTF_8))) {
            String header = in.readLine();
            if (header == null) throw new IOException("原始记录为空，无法导出。");
            String[] names = header.split(",", -1);
            Map<String,Integer> columns = new HashMap<>();
            for (int i = 0; i < names.length; i++) columns.put(names[i].trim(), i);
            for (String name : new String[]{"tick", "received_epoch_ms", "red_ac", "ir_ac", "ax_g", "ay_g", "az_g"}) {
                if (!columns.containsKey(name)) throw new IOException("原始记录格式不完整，缺少必要传感器数据。");
            }
            out.write("时间_s,墙钟时间,ppg0,ppg1,ax,ay,az,心率_bpm\n");
            String line;
            while ((line = in.readLine()) != null) {
                if (line.isEmpty()) continue;
                String[] cells = line.split(",", -1);
                try {
                    long tick = Long.parseLong(cell(cells, columns, "tick"));
                    long wallMs = Long.parseLong(cell(cells, columns, "received_epoch_ms"));
                    if (tick < 0 || previousTick >= 0 && tick <= previousTick) throw new IllegalArgumentException("tick order");
                    double red = finite(cells, columns, "red_ac");
                    double ir = finite(cells, columns, "ir_ac");
                    String ax = optionalMilliG(cells, columns, "ax_g");
                    String ay = optionalMilliG(cells, columns, "ay_g");
                    String az = optionalMilliG(cells, columns, "az_g");
                    out.write(String.format(Locale.ROOT, "%.2f", tick / fs));
                    out.write(',');
                    out.write(DateTimeFormatter.ISO_INSTANT.format(Instant.ofEpochMilli(wallMs)));
                    out.write(','); out.write(Double.toString(red));
                    out.write(','); out.write(Double.toString(ir));
                    out.write(','); out.write(ax); out.write(','); out.write(ay); out.write(','); out.write(az);
                    out.write(",\n");
                    previousTick = tick;
                    count++;
                } catch (IOException e) {
                    throw e;
                } catch (Exception e) {
                    throw new IOException("记录中存在缺失或无效的传感器样本，无法生成可重新分析的文件。", e);
                }
            }
            if (count == 0) throw new IOException("原始记录为空，无法导出。");
            out.flush();
        } catch (IOException e) {
            destination.delete();
            throw e;
        }
        return count;
    }

    private static String cell(String[] cells, Map<String,Integer> columns, String name) {
        int index = columns.get(name);
        if (index >= cells.length || cells[index].trim().isEmpty()) throw new IllegalArgumentException("missing " + name);
        return cells[index].trim();
    }

    private static double finite(String[] cells, Map<String,Integer> columns, String name) {
        double value = Double.parseDouble(cell(cells, columns, name));
        if (!Double.isFinite(value)) throw new IllegalArgumentException("non-finite " + name);
        return value;
    }

    private static String optionalMilliG(String[] cells, Map<String,Integer> columns, String name) {
        int index = columns.get(name);
        if (index >= cells.length) throw new IllegalArgumentException("missing " + name);
        String raw = cells[index].trim();
        if (raw.isEmpty()) return "";
        double g = Double.parseDouble(raw);
        if (!Double.isFinite(g)) throw new IllegalArgumentException("non-finite " + name);
        return BigDecimal.valueOf(g).multiply(BigDecimal.valueOf(1000)).stripTrailingZeros().toPlainString();
    }
}
