package com.zelvia.ppg.modelcheck;

import java.nio.file.*;
import org.json.*;

/** Runs the exact Android network client on the build host, with an authorized key. */
public final class AiClientLiveCheck {
    public static void main(String[] args) throws Exception {
        JSONObject config=new JSONObject(Files.readString(Path.of(args[0])));
        JSONArray messages=new JSONArray(Files.readString(Path.of(args[1])));
        int[] chunks={0};
        String answer=new AiClient().complete(new AiClient.Config(
            "https://api.deepseek.com/chat/completions",config.getString("model"),
            config.getString("key")),messages,partial->chunks[0]++);
        if(answer.isEmpty()||chunks[0]<1)throw new AssertionError("No streamed content");
        System.out.println("JAVA_SSE_PASS chunks="+chunks[0]+" characters="+answer.length());
    }
}
