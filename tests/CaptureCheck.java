package com.zelvia.ppg.modelcheck;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
public class CaptureCheck {
    static void check(boolean value){if(!value)throw new AssertionError();}
    public static void main(String[] args)throws Exception{
        UdpCapture.Parser p=new UdpCapture.Parser();
        check(p.feed("PPG:1,2,3,".getBytes(),10).isEmpty());
        byte[] tail="4,5\nPPG:6,7\nBAD\nPPG:NaN,2\n".getBytes();
        List<double[]> rows=p.feed(tail,tail.length);check(rows.size()==2&&rows.get(0)[4]==5&&rows.get(1).length==2&&p.errors==2);
        byte[] oversized=("X".repeat(900)+"\nPPG:1,2\n").getBytes();check(p.feed(oversized,oversized.length).size()==1);
        byte[] corrupt={80,80,71,58,49,44,(byte)255,50,10};check(p.feed(corrupt,corrupt.length).isEmpty());
        File root=new File(args[1]);root.mkdirs();
        final int testPort=19001;
        try(UdpCapture capture=new UdpCapture(testPort,points->{});DatagramSocket sender=new DatagramSocket()){
            byte[] hello="PPG:1,2,0,0,1000\n".getBytes();
            sender.send(new DatagramPacket(hello,hello.length,InetAddress.getLoopbackAddress(),testPort));
            long limit=System.nanoTime()+2_000_000_000L;while(capture.lastValidNanos==0&&System.nanoTime()<limit)Thread.sleep(5);
            capture.begin(root);
            List<String> lines=Files.readAllLines(Path.of(args[0]),StandardCharsets.UTF_8);
            for(int i=1;i<lines.size();i+=20){
                StringBuilder batch=new StringBuilder();
                for(int j=i;j<Math.min(i+20,lines.size());j++){
                    String[] r=lines.get(j).split(",",-1);batch.append("PPG:").append(r[2]).append(",").append(r[2]).append(",").append(r[3]).append(",").append(r[4]).append(",").append(r[5]).append("\n");
                }
                byte[] bytes=batch.toString().getBytes(StandardCharsets.US_ASCII);
                // Deliberately split one line across two datagrams.
                sender.send(new DatagramPacket(bytes,0,13,InetAddress.getLoopbackAddress(),testPort));
                sender.send(new DatagramPacket(bytes,13,bytes.length-13,InetAddress.getLoopbackAddress(),testPort));Thread.sleep(2);
            }
            limit=System.nanoTime()+3_000_000_000L;while(capture.count<6000&&System.nanoTime()<limit)Thread.sleep(5);
            File archive=capture.finish("STOPPED");check(capture.count==6000);check(new File(archive,"raw.bin").length()>0);
            check(Files.readAllLines(new File(archive,"samples.csv").toPath()).size()==6001);
            System.out.println("CAPTURE_PASS "+archive);
        }
    }
}
