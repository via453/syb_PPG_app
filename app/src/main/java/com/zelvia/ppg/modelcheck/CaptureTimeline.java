package com.zelvia.ppg.modelcheck;
/** Sample clock: confirm a persistent deficit after allowing delayed packets to catch up. */
public final class CaptureTimeline {
    private long firstNs, lastNs, lastTick=-1, deficitSince;
    public long append(int samples,long now) {
        if(lastTick<0){firstNs=now;lastNs=now;lastTick=samples-1;return 0;}
        long start=lastTick+1;
        long expectedEnd=Math.round((now-firstNs)/20_000_000.0);
        long deficit=expectedEnd-(lastTick+samples);
        if(deficit>12){
            if(deficitSince==0)deficitSince=now;
            if(now-lastNs>3_000_000_000L || now-deficitSince>=2_000_000_000L){start+=deficit;deficitSince=0;}
        }else deficitSince=0;
        lastTick=start+samples-1;lastNs=now;return start;
    }
}
