package com.zelvia.ppg.modelcheck;

import java.util.ArrayList;
import java.util.List;

/** Incremental ASCII line parser for the current ESP32 UDP text protocol. */
final class DatasetUdpParser {
    private final StringBuilder line = new StringBuilder();
    private boolean discard;
    long errors;

    List<double[]> feed(byte[] bytes, int offset, int size) {
        List<double[]> rows = new ArrayList<>();
        int end = Math.min(bytes.length, offset + size);
        for (int i = offset; i < end; i++) {
            int ch = bytes[i] & 0xff;
            if (ch == 10) {
                if (!discard) {
                    String text = line.toString().trim();
                    if (!text.isEmpty()) parse(text, rows);
                }
                line.setLength(0);
                discard = false;
            } else if (ch > 127 || ch == 0 || line.length() >= 512) {
                errors++;
                discard = true;
                line.setLength(0);
            } else if (!discard) {
                line.append((char) ch);
            }
        }
        return rows;
    }

    private void parse(String text, List<double[]> rows) {
        try {
            if (!text.startsWith("PPG:")) throw new IllegalArgumentException();
            String[] parts = text.substring(4).split(",", -1);
            if (parts.length != 2 && parts.length != 5) throw new IllegalArgumentException();
            double[] row = new double[parts.length];
            for (int i = 0; i < parts.length; i++) {
                row[i] = Double.parseDouble(parts[i].trim());
                if (!Double.isFinite(row[i])) throw new IllegalArgumentException();
            }
            rows.add(row);
        } catch (Exception e) { errors++; }
    }

    void reset() { line.setLength(0); discard = false; }
}
