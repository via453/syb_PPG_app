package com.zelvia.ppg.modelcheck;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicLong;

/** Exercises the dataset receiver over a real loopback UDP socket with a fake writer. */
public final class DatasetUdpSocketCheck {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static void send(DatagramSocket socket, int port, int start, int count) throws Exception {
        StringBuilder body = new StringBuilder();
        for (int i=0;i<count;i++) body.append("PPG:").append(start+i).append(',').append(start+i+1)
                .append(',').append(i).append(',').append(i+1).append(',').append(i+2).append('\n');
        byte[] bytes=body.toString().getBytes(StandardCharsets.US_ASCII);
        socket.send(new DatagramPacket(bytes,bytes.length,InetAddress.getLoopbackAddress(),port));
    }

    public static void main(String[] args) throws Exception {
        final int port=19003;
        AtomicLong samples=new AtomicLong();
        DatasetUdpCapture.Listener listener=new DatasetUdpCapture.Listener(){
            public void onState(String state,String detail){}
            public void onStats(long ppg,long acc,long last,long errors,long gaps,String sender){samples.set(ppg);}
            public void onError(String detail,Throwable error){throw new AssertionError(detail,error);}
        };
        try(DatasetUdpCapture receiver=new DatasetUdpCapture(port,listener);
            DatagramSocket sender=new DatagramSocket()){
            DatasetCaptureSession archive=new DatasetCaptureSession();
            receiver.beginSession(archive);
            send(sender,port,0,10);
            Thread.sleep(110);
            send(sender,port,10,10);
            Thread.sleep(650);
            send(sender,port,20,10);
            long deadline=System.currentTimeMillis()+2500;
            while(samples.get()<30&&System.currentTimeMillis()<deadline)Thread.sleep(10);
            check(samples.get()==30,"UDP sample count mismatch");
            check(archive.packets.size()==3,"raw packet count mismatch");
            int sessionRows=0;DatasetCaptureSession.PpgPoint first=null;for(DatasetCaptureSession.Packet packet:archive.packets)for(DatasetCaptureSession.PpgPoint point:packet.points){sessionRows++;if(first==null)first=point;}
            check(sessionRows>=20,"valid PPG samples after session start missing: "+sessionRows);
            check(Math.abs(first.row[2]/1000.0-first.axG)<0.00001,"raw ACC milli-g conversion mismatch");
            long sampleOffset=first.phoneMonotonicNs-archive.startedMonotonicNs;
            check(Math.abs(sampleOffset)<300_000_000L,"PPG receive-time anchor drifted unexpectedly: "+sampleOffset);
            check(archive.estimatedMissingPpg>=25,"long UDP gap was not estimated");
            check(archive.events.stream().anyMatch(e->e.startsWith("UDP_GAP:")),"UDP gap event missing");
            System.out.println("DATASET_UDP_SOCKET_PASS samples="+samples.get()+" estimatedMissing="+archive.estimatedMissingPpg);
        }
    }
}
