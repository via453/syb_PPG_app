package com.zelvia.ppg.modelcheck;

import java.nio.charset.StandardCharsets;
import java.util.List;

/** Regression checks for fragmented, batched, legacy and malformed ESP32 rows. */
public final class DatasetUdpParserCheck {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        DatasetUdpParser parser = new DatasetUdpParser();
        byte[] prefix = "PPG:1,2,3,".getBytes(StandardCharsets.US_ASCII);
        check(parser.feed(prefix, 0, prefix.length).isEmpty(), "partial line emitted early");
        byte[] suffix = "4,5\r\nPPG:6,7\nPPG:NaN,2\nBAD\n".getBytes(StandardCharsets.US_ASCII);
        List<double[]> rows = parser.feed(suffix, 0, suffix.length);
        check(rows.size() == 2, "valid/legacy rows were not retained");
        check(rows.get(0).length == 5 && rows.get(0)[4] == 5, "five-channel row parse mismatch");
        check(rows.get(1).length == 2 && rows.get(1)[1] == 7, "legacy two-channel row parse mismatch");
        check(parser.errors == 2, "malformed rows not counted");
        byte[] oversized = ("X".repeat(900) + "\nPPG:8,9\n").getBytes(StandardCharsets.US_ASCII);
        rows = parser.feed(oversized, 0, oversized.length);
        check(rows.size() == 1 && rows.get(0)[0] == 8, "parser did not recover after oversized line");
        byte[] corrupt = {80, 80, 71, 58, 49, 44, (byte) 255, 50, 10};
        check(parser.feed(corrupt, 0, corrupt.length).isEmpty(), "non-ASCII datagram accepted");
        System.out.println("DATASET_UDP_PARSER_PASS");
    }
}
