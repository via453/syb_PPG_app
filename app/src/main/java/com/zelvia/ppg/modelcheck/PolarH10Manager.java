package com.zelvia.ppg.modelcheck;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import com.polar.sdk.api.PolarBleApi;
import com.polar.sdk.api.PolarBleApiCallback;
import com.polar.sdk.api.PolarBleApiDefaultImpl;
import com.polar.sdk.api.errors.PolarInvalidArgument;
import com.polar.sdk.api.model.PolarDeviceInfo;
import com.polar.sdk.api.model.PolarEcgData;
import com.polar.sdk.api.model.PolarHrData;
import io.reactivex.rxjava3.android.schedulers.AndroidSchedulers;
import io.reactivex.rxjava3.disposables.CompositeDisposable;
import io.reactivex.rxjava3.disposables.Disposable;
import java.util.EnumSet;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicLong;

/** Owns the Polar SDK lifecycle and exposes raw H10 ECG/HR/RR samples. */
public final class PolarH10Manager implements AutoCloseable {
    public interface Listener {
        void onStatus(String status, String detail);
        void onDeviceFound(String identifier, String name, String address);
        void onEcgSample(long sequence, long phoneMonotonicNs, long deviceTimestampNs, float voltageUv, int sampleRateHz);
        void onHrSample(long sequence, long phoneMonotonicNs, int bpm, int[] rrMs);
        void onError(String stage, Throwable error);
    }
    private static final String TAG="PolarH10Manager";
    private final PolarBleApi api;
    private final CompositeDisposable streams=new CompositeDisposable();
    private final AtomicLong ecgSequence=new AtomicLong(), hrSequence=new AtomicLong();
    private final Listener listener;
    private final Handler scanHandler=new Handler(Looper.getMainLooper());
    private String connectedId;
    private Disposable search;
    private Runnable scanTimeout;
    private volatile boolean ecgReceived,hrReceived;
    private volatile long lastEcgMonotonicNs,lastHrMonotonicNs;
    public PolarH10Manager(Context context, Listener listener) {
        this.listener=listener;
        api=PolarBleApiDefaultImpl.defaultImplementation(context.getApplicationContext(), EnumSet.of(
                PolarBleApi.PolarBleSdkFeature.FEATURE_POLAR_ONLINE_STREAMING,
                PolarBleApi.PolarBleSdkFeature.FEATURE_DEVICE_INFO));
        api.setApiCallback(new PolarBleApiCallback() {
            @Override public void blePowerStateChanged(boolean powered){status(powered?"蓝牙已开启":"蓝牙已关闭","");}
            @Override public void deviceConnecting(PolarDeviceInfo info){status("连接中",info.getDeviceId());}
            @Override public void deviceConnected(PolarDeviceInfo info){connectedId=info.getDeviceId();ecgReceived=false;hrReceived=false;lastEcgMonotonicNs=0;lastHrMonotonicNs=0;status("已连接，等待数据流",info.getDeviceId());}
            @Override public void deviceDisconnected(PolarDeviceInfo info){if(info.getDeviceId().equals(connectedId)){connectedId=null;ecgReceived=false;hrReceived=false;lastEcgMonotonicNs=0;lastHrMonotonicNs=0;streams.clear();status("已断开",info.getDeviceId());}}
            @Override public void bleSdkFeatureReady(String id,PolarBleApi.PolarBleSdkFeature feature){if(feature==PolarBleApi.PolarBleSdkFeature.FEATURE_POLAR_ONLINE_STREAMING){if(connectedId==null)connectedId=id;status("已连接，启动ECG/HR",id);startStreams(id);}}
            @Override public void streamingFeaturesReady(String id,java.util.Set<? extends PolarBleApi.PolarDeviceDataType> f){}
            @Override public void hrFeatureReady(String id){}
            @Override public void hrNotificationReceived(String id,PolarHrData.PolarHrSample d){}
            @Override public void polarFtpFeatureReady(String id){}
            @Override public void disInformationReceived(String id,UUID uuid,String value){}
            @Override public void batteryLevelReceived(String id,int level){}
        });
    }
    public void scanAndConnect(){stopScan();status("搜索中","请确认 H10 已佩戴并开启");search=api.searchForDevice().observeOn(AndroidSchedulers.mainThread()).subscribe(info->{listener.onDeviceFound(info.getDeviceId(),info.getName(),info.getDeviceId());if(info.getName()!=null&&info.getName().toUpperCase().contains("H10")){stopScan();connect(info.getDeviceId());}},e->error("搜索",e));scanTimeout=()->{if(search!=null){stopScan();if(connectedId==null)status("未发现 Polar H10","请确认设备已开启并靠近手机后重试");}};scanHandler.postDelayed(scanTimeout,20_000);}
    public void connect(String id){try{status("连接中",id);api.connectToDevice(id);}catch(PolarInvalidArgument e){error("连接",e);}}
    private void startStreams(String id){streams.clear();try{
        Disposable ecg=api.requestStreamSettings(id,PolarBleApi.PolarDeviceDataType.ECG).toFlowable().flatMap(s->api.startEcgStreaming(id,s.maxSettings())).observeOn(AndroidSchedulers.mainThread()).subscribe(this::emitEcg,e->error("ECG数据流",e));
        Disposable hr=api.startHrStreaming(id).observeOn(AndroidSchedulers.mainThread()).subscribe(this::emitHr,e->error("HR数据流",e));
        streams.add(ecg);streams.add(hr);
    }catch(Throwable e){error("启动数据流",e);}}
    private void emitEcg(PolarEcgData data){long receivedNs=System.nanoTime();java.util.List<PolarEcgData.PolarEcgDataSample> samples=data.getSamples();if(!ecgReceived){ecgReceived=true;status(hrReceived?"ECG与HR数据流中":"ECG数据流中","ECG样本已到达");}long latestDeviceNs=samples.isEmpty()?0:samples.get(samples.size()-1).getTimeStamp();long batchSpanNs=samples.size()>1?(samples.size()-1)*1_000_000_000L/130:0;for(int i=0;i<samples.size();i++){PolarEcgData.PolarEcgDataSample s=samples.get(i);long deviceDelta=latestDeviceNs-s.getTimeStamp();long offset=deviceDelta>=0&&deviceDelta<=Math.max(1_000_000_000L,batchSpanNs*3)?deviceDelta:(samples.size()-1L-i)*1_000_000_000L/130;long phoneNs=receivedNs-offset;lastEcgMonotonicNs=phoneNs;listener.onEcgSample(ecgSequence.getAndIncrement(),phoneNs,s.getTimeStamp(),s.getVoltage(),130);}}
    private void emitHr(PolarHrData data){long now=System.nanoTime();if(!hrReceived){hrReceived=true;status(ecgReceived?"ECG与HR数据流中":"HR数据流中","HR/RR样本已到达");}for(PolarHrData.PolarHrSample s:data.getSamples()){java.util.List<Integer> values=s.getRrsMs();int[] rr=new int[values==null?0:values.size()];for(int i=0;i<rr.length;i++)rr[i]=values.get(i);int bpm=s.getHr();if(bpm>0&&bpm<=255)lastHrMonotonicNs=now;listener.onHrSample(hrSequence.getAndIncrement(),now,bpm,rr);}}
    private void status(String s,String d){if(listener!=null)listener.onStatus(s,d);}
    private void error(String stage,Throwable e){Log.e(TAG,stage,e);if(listener!=null)listener.onError(stage,e);}
    private void stopScan(){if(scanTimeout!=null){scanHandler.removeCallbacks(scanTimeout);scanTimeout=null;}if(search!=null){search.dispose();search=null;}}
    public boolean isConnected(){return connectedId!=null;}
    public String connectedDeviceId(){return connectedId==null?"":connectedId;}
    public long lastEcgMonotonicNs(){return lastEcgMonotonicNs;}
    public long lastHrMonotonicNs(){return lastHrMonotonicNs;}
    public boolean hasRecentEcg(long maxAgeNs){long last=lastEcgMonotonicNs;return last>0&&System.nanoTime()-last<=maxAgeNs;}
    public boolean hasRecentHr(long maxAgeNs){long last=lastHrMonotonicNs;return last>0&&System.nanoTime()-last<=maxAgeNs;}
    public void restartStreams(){if(connectedId!=null)startStreams(connectedId);else scanAndConnect();}
    public void stopStreams(){streams.clear();}
    public void disconnect(){stopScan();stopStreams();if(connectedId!=null){try{api.disconnectFromDevice(connectedId);}catch(PolarInvalidArgument ignored){}}connectedId=null;}
    @Override public void close(){disconnect();scanHandler.removeCallbacksAndMessages(null);api.shutDown();}
}
