package com.zelvia.ppg.modelcheck;

import java.util.ArrayList;
import java.util.List;

/** Test double used only by the host-side UDP socket test. */
final class DatasetCaptureSession {
    static final class PpgPoint {
        final long phoneMonotonicNs, reconstructedSequence;
        final double[] row;
        final double axG;
        PpgPoint(long phoneMonotonicNs, long reconstructedSequence, double[] row) {
            this.phoneMonotonicNs = phoneMonotonicNs;
            this.reconstructedSequence = reconstructedSequence;
            this.row = row; this.axG=row.length==5?row[2]/1000.0:Double.NaN;
        }
    }
    static final class Packet {
        final long receivedNs;
        final byte[] bytes;
        final PpgPoint[] points;
        Packet(long receivedNs, byte[] bytes, PpgPoint[] points) {
            this.receivedNs=receivedNs;this.bytes=bytes;this.points=points;
        }
    }
    final List<Packet> packets=new ArrayList<>();
    final List<String> events=new ArrayList<>();
    final long startedMonotonicNs=System.nanoTime();
    long parseErrors,estimatedMissingPpg;
    long preSessionPpgSamples,preSessionAccSamples;
    synchronized void recordPpgPacket(long ns,long wall,String sender,int parsedSamples,byte[] packet,PpgPoint[] points){packets.add(new Packet(ns,packet,points));}
    synchronized void recordEvent(long ns,String type,String detail){events.add(type+":"+detail);}
    synchronized void addParseErrors(long count){parseErrors+=count;}
    synchronized void addEstimatedMissingPpg(long count){estimatedMissingPpg+=count;}
    synchronized void addPreSessionPpgSamples(long count){preSessionPpgSamples+=count;}
    synchronized void addPreSessionAccSamples(long count){preSessionAccSamples+=count;}
}
