package com.zelvia.ppg.modelcheck;

import android.app.Activity;
import android.content.Context;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.*;
import android.widget.*;

/** Shared native typography, spacing, surfaces and vector marks. All dimensions are dp/sp. */
final class AppUi {
    static final int PAPER=Color.rgb(249,249,246), INK=Color.rgb(25,34,39), MUTED=Color.rgb(125,133,141), BLUE=Color.rgb(48,99,218), LINE=Color.rgb(228,230,230), TINT=Color.rgb(235,240,250), GREEN=Color.rgb(67,179,118), RED=Color.rgb(165,65,59);
    static int dp(Context c,int n){return Math.round(n*c.getResources().getDisplayMetrics().density);}
    static TextView text(Context c,String value,int size,int color,boolean bold){TextView v=new TextView(c);v.setText(value);v.setTextSize(size);v.setTextColor(color);v.setFontFeatureSettings("tnum");v.setIncludeFontPadding(false);v.setTypeface(android.graphics.Typeface.create(bold?"sans-serif-medium":"sans-serif",0));v.setLineSpacing(dp(c,3),1);return v;}
    static LinearLayout column(Context c){LinearLayout l=new LinearLayout(c);l.setOrientation(1);return l;}
    static LinearLayout row(Context c){LinearLayout l=new LinearLayout(c);l.setBaselineAligned(false);l.setGravity(Gravity.CENTER_VERTICAL);return l;}
    static void space(LinearLayout p,int h){p.addView(new View(p.getContext()),new LinearLayout.LayoutParams(1,dp(p.getContext(),h)));}
    static void line(LinearLayout p){View v=new View(p.getContext());v.setBackgroundColor(LINE);p.addView(v,new LinearLayout.LayoutParams(-1,dp(p.getContext(),1)));}
    static GradientDrawable surface(Context c,int color,int radius,int stroke){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(c,radius));if(stroke!=0)d.setStroke(dp(c,1),stroke);return d;}
    static void clickable(View v,int color,int radius,int stroke){v.setBackground(new RippleDrawable(android.content.res.ColorStateList.valueOf(0x183063DA),surface(v.getContext(),color,radius,stroke),null));v.setClickable(true);v.setFocusable(true);}
    static TextView action(Context c,String title,boolean primary,Runnable run){TextView b=text(c,title,16,primary?Color.WHITE:BLUE,true);b.setGravity(Gravity.CENTER);b.setMinHeight(dp(c,52));clickable(b,primary?BLUE:Color.TRANSPARENT,16,0);b.setOnClickListener(v->run.run());return b;}
    static void addAction(LinearLayout p,TextView b,int h){p.addView(b,new LinearLayout.LayoutParams(-1,dp(p.getContext(),h)));}
    static TextView iconButton(Context c,String mark,String description,Runnable run){TextView b=text(c,mark,25,INK,false);b.setGravity(Gravity.CENTER);b.setContentDescription(description);clickable(b,Color.TRANSPARENT,24,0);b.setOnClickListener(v->run.run());return b;}
    static ImageView drawableIcon(Context c,int resourceId,String description){ImageView v=new ImageView(c);v.setImageResource(resourceId);v.setScaleType(ImageView.ScaleType.CENTER_INSIDE);v.setContentDescription(description);return v;}
    static LinearLayout toolbar(Activity c,String title,Runnable back,Runnable menu){LinearLayout r=row(c);TextView b=iconButton(c,"‹","返回",back);r.addView(b,new LinearLayout.LayoutParams(dp(c,44),dp(c,48)));TextView t=text(c,title,18,INK,true);t.setGravity(Gravity.CENTER);r.addView(t,new LinearLayout.LayoutParams(0,-2,1));TextView m=iconButton(c,"···","更多选项",menu);r.addView(m,new LinearLayout.LayoutParams(dp(c,44),dp(c,48)));return r;}
    static ScrollView scroll(Context c,View body){ScrollView s=new ScrollView(c);s.setFillViewport(true);s.setClipToPadding(false);s.setVerticalScrollBarEnabled(false);s.addView(body);return s;}
    static void window(Activity a,View root){a.getWindow().setStatusBarColor(PAPER);a.getWindow().setNavigationBarColor(PAPER);a.getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);root.setBackgroundColor(PAPER);root.setOnApplyWindowInsetsListener((v,i)->{v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());return i.consumeSystemWindowInsets();});a.setContentView(root);root.requestApplyInsets();}
    static String duration(double s){int n=(int)Math.max(0,s);return n>=3600?String.format(java.util.Locale.ROOT,"%d:%02d:%02d",n/3600,n/60%60,n%60):String.format(java.util.Locale.ROOT,"%02d:%02d",n/60,n%60);}
    static String number(double n){return Double.isFinite(n)?String.format(java.util.Locale.CHINA,"%.0f",n):"—";}
    static String decimal(double n){return Double.isFinite(n)?String.format(java.util.Locale.CHINA,"%.1f",n):"—";}
    static final class Mark extends View {
        final String kind;int color;final Paint p=new Paint(3);
        Mark(Context c,String k,int col){super(c);kind=k;color=col;setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);}
        void color(int c){color=c;invalidate();}
        void path(Canvas c,float... a){Path q=new Path();q.moveTo(a[0],a[1]);for(int i=2;i<a.length;i+=2)q.lineTo(a[i],a[i+1]);c.drawPath(q,p);}
        void polarChestStrap(Canvas c,float dx,float scale){
            c.save();c.translate(dx,0);c.scale(scale,scale);
            p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1.8f);p.setColor(color);
            c.drawRoundRect(2,11,30,21,5,5,p);path(c,3,14,8,14);path(c,3,18,8,18);path(c,24,14,29,14);path(c,24,18,29,18);
            p.setStyle(Paint.Style.FILL);p.setColor(Color.argb(35,Color.red(color),Color.green(color),Color.blue(color)));c.drawRoundRect(11,7,21,25,4,4,p);
            p.setStyle(Paint.Style.STROKE);p.setColor(color);c.drawRoundRect(11,7,21,25,4,4,p);path(c,12.5f,16,14.5f,16,16,13.5f,17.5f,18.5f,19,16,20,16);
            p.setStyle(Paint.Style.FILL);p.setColor(color);c.drawCircle(5,16,1.3f,p);c.drawCircle(27,16,1.3f,p);c.restore();
        }
        void ppgWristSensor(Canvas c){
            p.setStrokeWidth(1.7f);p.setStrokeCap(Paint.Cap.ROUND);p.setStrokeJoin(Paint.Join.ROUND);
            p.setStyle(Paint.Style.STROKE);p.setColor(color);
            c.drawRoundRect(12,2,20,20,4,4,p);c.drawRoundRect(8,16,24,22,4,4,p);
            p.setStyle(Paint.Style.FILL);p.setColor(Color.argb(35,Color.red(color),Color.green(color),Color.blue(color)));c.drawRoundRect(9,4,23,11,3.5f,3.5f,p);
            p.setStyle(Paint.Style.STROKE);p.setColor(color);c.drawRoundRect(9,4,23,11,3.5f,3.5f,p);
            p.setStyle(Paint.Style.FILL);p.setColor(Color.rgb(246,82,88));c.drawCircle(16,7.5f,1.8f,p);
            p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1.4f);p.setColor(color);path(c,16,11,16,17,13,20);path(c,16,17,19,20);
            p.setStyle(Paint.Style.FILL);p.setColor(Color.argb(35,Color.red(color),Color.green(color),Color.blue(color)));c.drawRoundRect(8,20,24,29,3,3,p);
            p.setStyle(Paint.Style.STROKE);p.setColor(color);c.drawRoundRect(8,20,24,29,3,3,p);path(c,10,20,10,29);path(c,22,20,22,29);p.setStyle(Paint.Style.FILL);c.drawCircle(16,24.5f,1.2f,p);c.drawCircle(19.5f,24.5f,1.2f,p);
        }
        @Override protected void onDraw(Canvas canvas){Canvas c=canvas;c.save();c.scale(getWidth()/32f,getHeight()/32f);p.setColor(color);p.setStrokeWidth(1.8f);p.setStyle(Paint.Style.STROKE);p.setStrokeCap(Paint.Cap.ROUND);p.setStrokeJoin(Paint.Join.ROUND);
            switch(kind){
            case "记录":c.drawRoundRect(7,3,25,29,3,3,p);path(c,12,10,20,10);path(c,12,16,22,16);path(c,12,22,18,22);break;
            case "设置":c.drawCircle(16,16,10,p);c.drawCircle(16,16,3.5f,p);for(int i=0;i<8;i++){c.save();c.rotate(i*45,16,16);path(c,16,2,16,6);c.restore();}break;
            case "传感器":c.drawRoundRect(6,7,26,25,6,6,p);path(c,12,3,20,3);path(c,12,29,20,29);path(c,10,17,14,17,16,12,19,21,22,17);break;
            case "设备":ppgWristSensor(c);break;
            case "ESP32 PPG设备":ppgWristSensor(c);break;
            case "Polar H10":polarChestStrap(c,0,1);break;
            case "采集":c.drawRoundRect(5,4,27,29,3,3,p);c.drawRoundRect(11,2,21,7,2,2,p);path(c,9,15,12,15,14,11,17,20,20,14,23,14);path(c,9,24,12,24);path(c,20,24,23,24);break;
            case "同步":c.drawArc(6,6,26,26,210,220,false,p);path(c,8,10,8,16,13,13);c.drawArc(6,6,26,26,30,220,false,p);path(c,24,22,24,16,19,19);break;
            case "导入":path(c,7,19,7,27,25,27,25,19);path(c,16,3,16,21);path(c,10,15,16,21,22,15);break;
            case "力量训练":path(c,3,16,29,16);c.drawRoundRect(5,9,10,23,1,1,p);c.drawRoundRect(22,9,27,23,1,1,p);break;
            case "球类":c.drawCircle(16,16,12,p);path(c,4,16,28,16);path(c,16,4,16,28);c.drawOval(10,4,22,28,p);break;
            case "跳绳":c.drawArc(5,3,27,27,180,180,false,p);path(c,5,15,5,27,10,27,10,20);path(c,27,15,27,27,22,27,22,20);break;
            case "其他":for(int i=0;i<3;i++)c.drawCircle(7+i*9,16,1.8f,p);break;
            case "瑜伽或拉伸":c.drawCircle(16,5,3,p);path(c,13,11,19,11,23,22,28,26,4,26,9,22,13,11);path(c,11,26,16,21,21,26);break;
            case "骑行":c.drawCircle(7,23,6,p);c.drawCircle(25,23,6,p);path(c,7,23,13,12,20,23,7,23);path(c,13,12,22,12,25,23);c.drawCircle(20,5,2.5f,p);break;
            case "心率":path(c,3,17,10,17,14,9,19,24,23,15,29,15);break;
            default:c.drawCircle(19,5,3,p);path(c,16,11,22,14,27,10);path(c,16,11,12,19,20,23,23,29);path(c,12,19,9,27,3,27);path(c,16,11,10,10,7,16);
            }c.restore();}
    }
}
