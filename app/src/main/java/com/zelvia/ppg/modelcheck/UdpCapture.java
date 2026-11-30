package com.zelvia.ppg.modelcheck;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import org.json.*;

/** One socket owner, bounded line buffer, immutable per-exercise archive. */
public final class UdpCapture implements AutoCloseable {
    // Activity instances may overlap during relaunch. Ownership belongs to the process.
    private static final Map<Integer,UdpCapture> owners=new HashMap<>();
    public static final class Parser {
        private final StringBuilder line=new StringBuilder();
        private boolean discard;
        public long errors;
        public List<double[]> feed(byte[] bytes,int size){
            List<double[]> rows=new ArrayList<>();
            for(int i=0;i<size;i++){
                int ch=bytes[i]&255;
                if(ch==10){
                    if(!discard){String s=line.toString().trim();if(!s.isEmpty())try{
                        if(!s.startsWith("PPG:"))throw new IllegalArgumentException();
                        String[] parts=s.substring(4).split(",",-1);
                        if(parts.length!=2&&parts.length!=5)throw new IllegalArgumentException();
                        double[] row=new double[parts.length];
                        for(int k=0;k<parts.length;k++){row[k]=Double.parseDouble(parts[k].trim());if(!Double.isFinite(row[k]))throw new IllegalArgumentException();}
                        rows.add(row);
                    }catch(Exception e){errors++;}}
                    line.setLength(0);discard=false;
                }else if(ch>127||ch==0||line.length()>=512){if(!discard)errors++;discard=true;line.setLength(0);}
                else if(!discard)line.append((char)ch);
            }
            return rows;
        }
        public void reset(){line.setLength(0);discard=false;}
    }
    private final DatagramSocket socket;
    private final Thread thread;
    private final Parser parser=new Parser();
    private volatile boolean closed;
    public volatile String sender="",error="";
    public volatile long lastValidNanos, count, startedNanos;
    public volatile boolean recording;
    public File directory;
    private DataOutputStream raw;
    private BufferedWriter packets,csv;
    private long originMillis,lastTick=-1,packetIndex,offset;
    private String pinned="";
    private final Consumer<JSONArray> onlineListener;
    private ExecutorService onlineWorker=Executors.newSingleThreadExecutor();
    private final ArrayList<double[]> onlineBatch=new ArrayList<>();
    private final JSONArray onlineRows=new JSONArray();
    private PyObject onlineSession;
    private long onlineBatchStartTick;
    public UdpCapture(int port,Consumer<JSONArray> onlineListener)throws IOException{
        this.onlineListener=onlineListener;
        synchronized(owners){
            UdpCapture previous=owners.remove(port);
            if(previous!=null)previous.close();
            DatagramSocket candidate=new DatagramSocket(null);
            try{
                candidate.setReceiveBufferSize(1024*1024);
                candidate.bind(new InetSocketAddress(port));candidate.setSoTimeout(500);
            }catch(IOException|RuntimeException e){candidate.close();onlineWorker.shutdown();throw e;}
            socket=candidate;
            thread=new Thread(this::receive,"ppg-udp");
            owners.put(port,this);
            thread.start();
        }
    }
    public synchronized void begin(File root)throws IOException{
        if(recording)throw new IOException("已经在采集");
        if(onlineWorker.isShutdown())onlineWorker=Executors.newSingleThreadExecutor();
        if(lastValidNanos==0||System.nanoTime()-lastValidNanos>3_000_000_000L)throw new IOException("请先等待设备连接");
        directory=new File(root,UUID.randomUUID().toString());
        if(!directory.mkdirs())throw new IOException("无法创建采集目录");
        try{
            raw=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(new File(directory,"raw.bin"))));
            packets=new BufferedWriter(new FileWriter(new File(directory,"packets.csv")));
            packets.write("packet,received_epoch_ms,received_monotonic_ns,sender,offset,size\n");
            csv=new BufferedWriter(new OutputStreamWriter(new FileOutputStream(new File(directory,"samples.csv")),StandardCharsets.UTF_8));
            csv.write("tick,received_epoch_ms,red_ac,ir_ac,ax_g,ay_g,az_g\n");
            count=0;lastTick=-1;packetIndex=0;offset=0;originMillis=0;pinned=sender;
            parser.reset();startedNanos=System.nanoTime();recording=true;metadata("RECORDING");
            synchronized(onlineRows){while(onlineRows.length()>0)onlineRows.remove(0);}
            onlineBatch.clear();onlineSession=Python.getInstance().getModule("online_runtime").callAttr("OnlineCapture");
        }catch(Exception e){finish("ERROR");throw new IOException(e);}
    }
    private void receive(){
        byte[] buffer=new byte[65507];DatagramPacket packet=new DatagramPacket(buffer,buffer.length);
        while(!closed)try{
            packet.setLength(buffer.length);socket.receive(packet);
            long now=System.nanoTime(),wall=System.currentTimeMillis();
            synchronized(this){
                if(closed)continue;
                String from=packet.getAddress().getHostAddress();
                if(recording&&!from.equals(pinned))continue;
                if(!recording&&!sender.isEmpty()&&!from.equals(sender)&&now-lastValidNanos<3_000_000_000L)continue;
                if(!from.equals(sender))parser.reset();
                List<double[]> rows=parser.feed(buffer,packet.getLength());
                if(!rows.isEmpty()){sender=from;lastValidNanos=now;}
                if(!recording)continue;
                raw.write(buffer,0,packet.getLength());
                packets.write(packetIndex+++","+wall+","+now+","+from+","+offset+","+packet.getLength()+"\n");offset+=packet.getLength();
                if(!rows.isEmpty()){
                    long endTick;
                    if(lastTick<0){endTick=rows.size()-1;originMillis=wall-endTick*10;}
                    else {long expected=lastTick+rows.size();
                        // Detect a local interruption, never turn accumulated clock drift into gaps.
                        long missing=Math.round((now-previousSamplePacketNanos)/10_000_000.0)-rows.size();
                        endTick=expected+(missing>25?missing:0);
                    }
                    previousSamplePacketNanos=now;
                    long tick=endTick-rows.size()+1;
                    if(lastTick>=0&&tick>lastTick+1){long missing=tick-lastTick-1;if(missing>25){resetOnlineAt(tick/100.0);}}
                    for(double[] r:rows){csv.write(tick+","+(originMillis+tick*10)+","+r[0]+","+r[1]+","+(r.length==5?r[2]/1000:"")+","+(r.length==5?r[3]/1000:"")+","+(r.length==5?r[4]/1000:"")+"\n");if(r.length==5){if(onlineBatch.isEmpty())onlineBatchStartTick=tick;onlineBatch.add(new double[]{r[0],r[1],r[2]/1000,r[3]/1000,r[4]/1000});if(onlineBatch.size()>=100)flushOnline();}else resetOnlineAt(tick/100.0);tick++;count++;}
                    lastTick=endTick;
                }
                // Flush at packet boundaries: files survive normal interruption and process termination.
                raw.flush();packets.flush();csv.flush();
            }
        }catch(SocketTimeoutException ignored){}catch(Exception e){if(!closed){error="采集连接已停止："+e.getMessage();synchronized(this){finish("ERROR");}closed=true;socket.close();}}
    }
    private long previousSamplePacketNanos;
    private void resetOnlineAt(double gapTime){
        flushOnline();onlineBatch.clear();synchronized(onlineRows){try{onlineRows.put(new JSONObject().put("t_end",gapTime).put("bpm",JSONObject.NULL).put("status","GAP"));}catch(JSONException ignored){}}
        onlineWorker.execute(()->{if(onlineSession!=null)onlineSession.callAttr("reset_json",gapTime);});
    }
    private void flushOnline(){
        if(onlineBatch.isEmpty()||onlineSession==null)return;
        JSONArray batch;
        try{batch=new JSONArray();for(double[] row:onlineBatch){JSONArray values=new JSONArray();for(double value:row)values.put(value);batch.put(values);}}
        catch(JSONException e){error="实时数据打包失败";onlineBatch.clear();return;}
        String encoded=batch.toString();double offset=onlineBatchStartTick/100.0;onlineBatch.clear();
        onlineWorker.execute(()->{try{
            JSONObject result=new JSONObject(onlineSession.callAttr("push_json",encoded,offset).toString());
            JSONArray windows=result.optJSONArray("windows");if(windows==null||windows.length()==0)return;
            JSONArray snapshot;
            synchronized(onlineRows){for(int i=0;i<windows.length();i++)onlineRows.put(windows.getJSONObject(i));snapshot=new JSONArray(onlineRows.toString());
                try(Writer out=new OutputStreamWriter(new FileOutputStream(new File(directory,"realtime_online.json")),StandardCharsets.UTF_8)){
                    out.write(new JSONObject().put("version",result.optString("version")).put("algorithm_version",result.optString("algorithm_version")).put("model_sha256",result.optString("model_sha256")).put("input_fs",100).put("resampled_fs",125).put("resampler",result.optString("resampler")).put("mode",result.optString("mode")).put("windows",snapshot).toString());
                }}
            onlineListener.accept(snapshot);
        }catch(Exception e){error="实时心率计算失败："+e.getMessage();}}
        );
    }
    public synchronized File finish(String state){
        flushOnline();
        recording=false;
        for(Closeable stream:new Closeable[]{raw,packets,csv})if(stream!=null)try{stream.close();}catch(IOException e){error="采集文件保存失败";}
        raw=null;packets=null;csv=null;
        onlineWorker.shutdown();try{if(!onlineWorker.awaitTermination(30,TimeUnit.SECONDS))error="实时计算尚未完成";}catch(InterruptedException e){Thread.currentThread().interrupt();error="实时计算等待中断";}
        if(directory!=null)try{metadata(state);}catch(IOException e){error="采集状态保存失败";}
        return directory;
    }
    private void metadata(String state)throws IOException{
        try(Writer w=new OutputStreamWriter(new FileOutputStream(new File(directory,"capture.json")),StandardCharsets.UTF_8)){
            w.write("{\"recording_id\":\""+directory.getName()+"\",\"source\":\"WIFI\",\"state\":\""+state+"\",\"fs\":100,\"acc_unit\":\"g\",\"sender\":\""+pinned+"\",\"sample_count\":"+count+",\"parse_errors\":"+parser.errors+",\"gap_threshold_ms\":250,\"timeline_version\":2}");
        }
    }
    public void close(){closed=true;socket.close();synchronized(this){if(recording)finish("INTERRUPTED");else onlineWorker.shutdown();}}
}
