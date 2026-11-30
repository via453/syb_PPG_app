package com.zelvia.ppg.modelcheck;
import android.content.Context;
import android.graphics.*;
import android.view.View;
import android.view.MotionEvent;
import org.json.*;

/** Draw actual model windows; missing BPM breaks the line. */
public final class HeartRateChart extends View {
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
    private JSONArray rows=new JSONArray();
    private double duration=60,low=50,high=100;
    private String caption="bpm";
    private boolean compact;
    private int selected=-1;
    public void setCompact(boolean value){compact=value;invalidate();}
    public HeartRateChart(Context context){super(context);}
    public void setData(JSONArray windows,double seconds){
        rows=windows==null?new JSONArray():windows;duration=Math.max(1,seconds);low=Double.POSITIVE_INFINITY;high=Double.NEGATIVE_INFINITY;
        for(int i=0;i<rows.length();i++){JSONObject r=rows.optJSONObject(i);if(r!=null&&!r.isNull("bpm")){double v=r.optDouble("bpm");low=Math.min(low,v);high=Math.max(high,v);}}
        if(!Double.isFinite(low)){low=50;high=100;}low=Math.floor((low-5)/5)*5;high=Math.ceil((high+5)/5)*5;invalidate();
    }
    public void setData(JSONArray windows,double seconds,String label){caption=label;setData(windows,seconds);}
    @Override protected void onDraw(Canvas c){
        super.onDraw(c);float scale=getResources().getDisplayMetrics().density;
        float left=(compact?1:32)*scale,right=getWidth()-(compact?1:12)*scale,top=(compact?3:12)*scale,bottom=getHeight()-(compact?3:27)*scale;
        if(right<=left||bottom<=top)return;
        paint.setTextSize(11*scale);paint.setStrokeWidth(scale);paint.setStyle(Paint.Style.FILL);
        if(!compact)for(int i=0;i<=2;i++){float y=top+(bottom-top)*i/2;paint.setColor(AppUi.LINE);c.drawLine(left,y,right,y,paint);paint.setColor(AppUi.MUTED);c.drawText(String.format(java.util.Locale.ROOT,"%.0f",high-(high-low)*i/2),0,y+4*scale,paint);float x=left+(right-left)*i/2;paint.setTextAlign(i==0?Paint.Align.LEFT:i==2?Paint.Align.RIGHT:Paint.Align.CENTER);c.drawText(AppUi.duration(duration*i/2),x,bottom+20*scale,paint);paint.setTextAlign(Paint.Align.LEFT);}
        paint.setColor(AppUi.BLUE);paint.setStrokeWidth((compact?1.5f:2)*scale);
        boolean previous=false;float px=0,py=0;double time=-1;
        for(int i=0;i<rows.length();i++){JSONObject row=rows.optJSONObject(i);if(row==null||row.isNull("bpm")){previous=false;continue;}double t=row.optDouble("t_end");if(t<0||t>duration||!Double.isFinite(row.optDouble("bpm"))){previous=false;continue;}float x=left+(float)(t/duration)*(right-left),y=bottom-(float)((row.optDouble("bpm")-low)/(high-low))*(bottom-top);if(previous&&t>time&&t-time<=3)c.drawLine(px,py,x,y,paint);if(!compact)c.drawCircle(x,y,1.5f*scale,paint);previous=true;px=x;py=y;time=t;}
        if(!compact&&selected>=0&&selected<rows.length()){JSONObject row=rows.optJSONObject(selected);if(row!=null&&!row.isNull("bpm")){float x=left+(float)(row.optDouble("t_end")/duration)*(right-left);paint.setColor(0x803063DA);c.drawLine(x,top,x,bottom,paint);String value=AppUi.duration(row.optDouble("t_end"))+" · "+AppUi.decimal(row.optDouble("bpm"))+" bpm";paint.setColor(AppUi.INK);paint.setTextSize(12*scale);float width=paint.measureText(value);float tx=Math.min(right-width,Math.max(left,x-width/2));c.drawText(value,tx,top+15*scale,paint);}}
    }
    @Override public boolean onTouchEvent(MotionEvent e){if(compact)return false;float density=getResources().getDisplayMetrics().density;double target=(e.getX()-32*density)/Math.max(1,getWidth()-44*density)*duration;int best=-1;double distance=Double.POSITIVE_INFINITY;for(int i=0;i<rows.length();i++){JSONObject r=rows.optJSONObject(i);if(r==null||r.isNull("bpm"))continue;double d=Math.abs(r.optDouble("t_end")-target);if(d<distance){best=i;distance=d;}}selected=distance<=Math.max(2,duration*.025)?best:-1;if(e.getAction()==MotionEvent.ACTION_UP)performClick();getParent().requestDisallowInterceptTouchEvent(e.getAction()==MotionEvent.ACTION_MOVE);invalidate();return true;}
    @Override public boolean performClick(){super.performClick();return true;}
}
