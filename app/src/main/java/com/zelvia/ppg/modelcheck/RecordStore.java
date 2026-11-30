package com.zelvia.ppg.modelcheck;

import android.content.Context;
import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Immutable recording identity; reports and conversations persist in the same archive. */
final class RecordStore {
    private final Context context;
    RecordStore(Context c){context=c;}
    static JSONObject read(File f)throws Exception{return new JSONObject(new String(Files.readAllBytes(f.toPath()),StandardCharsets.UTF_8));}
    static synchronized void write(File f,JSONObject object)throws Exception{File tmp=new File(f.getParentFile(),f.getName()+".tmp");Files.write(tmp.toPath(),object.toString().getBytes(StandardCharsets.UTF_8));Files.move(tmp.toPath(),f.toPath(),StandardCopyOption.REPLACE_EXISTING);}
    JSONObject load(File dir)throws Exception{
        File session=new File(dir,"session.json");JSONObject s=session.exists()?read(session):new JSONObject();
        if(!s.has("created_at"))s.put("created_at",created(dir));
        if(!s.has("activity")){int old=s.optInt("exercise",0);String[] types={"运动","慢跑","快走","骑行","力量训练","跳绳","球类","瑜伽或拉伸","其他"};s.put("activity",old>0&&old<types.length?types[old]:"运动");}
        File meta=new File(dir,"capture.json");
        if(meta.exists()){String state=read(meta).optString("state","INTERRUPTED");s.put("state",state.equals("RECORDING")?"INTERRUPTED":state);}
        else if(!s.has("state"))s.put("state","STOPPED");
        if(!s.has("result")){File finalFile=new File(dir,"final_offline.json");if(finalFile.exists())s.put("result",read(finalFile));}
        if(!s.has("history"))s.put("history",new JSONArray());
        return s;
    }
    private long created(File dir){File raw=new File(dir,"samples.csv");try{if(raw.exists())try(BufferedReader r=new BufferedReader(new InputStreamReader(new FileInputStream(raw),StandardCharsets.UTF_8))){r.readLine();String line=r.readLine();if(line!=null)return Long.parseLong(line.split(",")[1]);}}catch(Exception ignored){}File f=new File(dir,"capture.json");try{return Files.readAttributes((f.exists()?f:dir).toPath(),java.nio.file.attribute.BasicFileAttributes.class).creationTime().toMillis();}catch(Exception e){return dir.lastModified();}}
    void save(File dir,JSONObject s)throws Exception{write(new File(dir,"session.json"),s);}
    File createImport()throws IOException{File dir=new File(context.getFilesDir(),"imports/"+UUID.randomUUID());if(!dir.mkdirs())throw new IOException("无法保存记录");return dir;}
    List<File> list(){List<File> result=new ArrayList<>();for(String root:new String[]{"captures","imports"}){File[] dirs=new File(context.getFilesDir(),root).listFiles(File::isDirectory);if(dirs!=null)for(File dir:dirs)if(new File(dir,"session.json").exists()||new File(dir,"capture.json").exists())result.add(dir);}result.sort((a,b)->Long.compare(date(b),date(a)));return result;}
    long date(File dir){try{return load(dir).optLong("created_at",dir.lastModified());}catch(Exception e){return dir.lastModified();}}
    void migrate(){try{File legacy=new File(context.getFilesDir(),"last-session.json");if(!legacy.exists())return;JSONObject s=read(legacy);JSONObject r=s.optJSONObject("result");if(r==null||!r.optString("recording_id").isEmpty())return;File dir=new File(context.getFilesDir(),"imports/legacy");if(new File(dir,"session.json").exists())return;if(!dir.exists()&&!dir.mkdirs())return;s.put("created_at",legacy.lastModified()).put("state","STOPPED");String ext=s.optString("filename").toLowerCase(Locale.ROOT).endsWith(".npz")?"npz":"csv";File input=new File(context.getFilesDir(),"recording."+ext);if(input.exists()){String name="source."+ext;Files.copy(input.toPath(),new File(dir,name).toPath(),StandardCopyOption.REPLACE_EXISTING);s.put("input",name);}save(dir,s);}catch(Exception ignored){}}
    static double duration(File dir,JSONObject s){JSONObject r=s.optJSONObject("result");if(r!=null)return r.optDouble("duration_seconds",0);if(s.has("duration_seconds"))return s.optDouble("duration_seconds",0);try{JSONObject meta=read(new File(dir,"capture.json"));return meta.optLong("sample_count")/meta.optDouble("fs",100);}catch(Exception ignored){return 0;}}
    static String status(JSONObject s){if("INTERRUPTED".equals(s.optString("state"))||"ERROR".equals(s.optString("state")))return "未完成";if(s.has("result"))return "报告已生成";if(s.has("analysis_error"))return "报告待重试";return "等待分析";}
}
