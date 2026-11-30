package org.json;

import java.util.LinkedHashMap;
import java.util.Map;

public class JSONObject {
    public static final Object NULL = new Object() { @Override public String toString(){return "null";} };
    private final Map<String,Object> values = new LinkedHashMap<>();
    public JSONObject() {}
    public JSONObject(String json) {
        String body=json.trim();
        if(body.startsWith("{")&&body.endsWith("}"))body=body.substring(1,body.length()-1);
        for(String part:body.split(",")){
            String[] pair=part.split(":",2);if(pair.length!=2)continue;
            String key=unquote(pair[0].trim()),value=pair[1].trim();
            if(value.startsWith("\""))values.put(key,unquote(value));
            else try{values.put(key,Long.parseLong(value));}catch(Exception ignored){}
        }
    }
    public JSONObject put(String key,Object value){values.put(key,value);return this;}
    public int optInt(String key,int fallback){Object v=values.get(key);return v instanceof Number?((Number)v).intValue():fallback;}
    public long optLong(String key,long fallback){Object v=values.get(key);return v instanceof Number?((Number)v).longValue():fallback;}
    public String optString(String key){Object v=values.get(key);return v==null?"":v.toString();}
    public String toString(int indent){return toString();}
    @Override public String toString(){StringBuilder out=new StringBuilder("{");boolean first=true;for(Map.Entry<String,Object> e:values.entrySet()){if(!first)out.append(',');first=false;out.append(quote(e.getKey())).append(':');Object v=e.getValue();if(v==NULL)out.append("null");else if(v instanceof String)out.append(quote((String)v));else out.append(v);}return out.append('}').toString();}
    private static String quote(String s){return "\""+s.replace("\\","\\\\").replace("\"","\\\"")+"\"";}
    private static String unquote(String s){if(s.startsWith("\"")&&s.endsWith("\""))s=s.substring(1,s.length()-1);return s.replace("\\\"","\"").replace("\\\\","\\");}
}
