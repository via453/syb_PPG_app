package com.zelvia.ppg.modelcheck;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;

public final class AiClient {
    public static final class Config {final String endpoint,model,key;Config(String endpoint,String model,String key){this.endpoint=endpoint;this.model=model;this.key=key;}}
    public interface Update {void accept(String text);}
    private volatile HttpURLConnection active;
    public void cancel(){HttpURLConnection c=active;if(c!=null)c.disconnect();}
    public String complete(Config config,JSONArray messages,Update update)throws Exception{
        URL url=new URL(config.endpoint);if(!url.getProtocol().equals("https"))throw new IOException("AI 接口必须使用 HTTPS");
        HttpURLConnection c=(HttpURLConnection)url.openConnection();active=c;
        c.setInstanceFollowRedirects(false);c.setRequestMethod("POST");c.setDoOutput(true);c.setConnectTimeout(15000);c.setReadTimeout(20000);
        c.setRequestProperty("Authorization","Bearer "+config.key);c.setRequestProperty("Content-Type","application/json");c.setRequestProperty("Accept","text/event-stream");
        JSONObject body=new JSONObject().put("model",config.model).put("messages",messages).put("stream",true).put("temperature",0.3).put("max_tokens",500);
        try{
            try(OutputStream out=c.getOutputStream()){out.write(body.toString().getBytes(StandardCharsets.UTF_8));}
            int code=c.getResponseCode();if(code!=200)throw new IOException(code==401?"密钥无效（401），请检查 AI 设置":code==402?"API 余额不足（402）":code==429?"请求过于频繁（429），请稍后重试":"AI 服务返回 HTTP "+code+"，请检查地址和模型名");
            StringBuilder answer=new StringBuilder();boolean ended=false;long start=System.nanoTime();
            try(BufferedReader reader=new BufferedReader(new InputStreamReader(c.getInputStream(),StandardCharsets.UTF_8))){
                String line;while((line=reader.readLine())!=null){
                    if(Thread.currentThread().isInterrupted())throw new IOException("请求已取消");if((System.nanoTime()-start)>90_000_000_000L)throw new IOException("AI 回答超时，请重试");
                    if(!line.startsWith("data:"))continue;String data=line.substring(5).trim();if(data.equals("[DONE]")){ended=true;break;}if(data.isEmpty())continue;
                    JSONObject event=new JSONObject(data);if(event.has("error"))throw new IOException("AI 流式回答中断");JSONArray choices=event.optJSONArray("choices");if(choices==null||choices.length()==0)continue;
                    JSONObject choice=choices.getJSONObject(0),delta=choice.optJSONObject("delta");if(delta!=null&&!delta.isNull("content")){answer.append(delta.optString("content"));update.accept(answer.toString());}
                    if(!choice.isNull("finish_reason")){if(!choice.optString("finish_reason").equals("stop"))throw new IOException("AI 回答未完整结束，请重试");ended=true;}
                }
            }
            if(!ended||answer.toString().trim().isEmpty())throw new IOException("没有收到完整 AI 回答，请重试");return answer.toString();
        }finally{c.disconnect();active=null;}
    }
}
