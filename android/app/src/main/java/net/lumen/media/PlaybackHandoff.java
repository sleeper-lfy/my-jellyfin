package net.lumen.media;

import org.json.JSONObject;

/** Only transfer control after the matching desktop command was acknowledged. */
final class PlaybackHandoff {
    static JSONObject request(Api api,JSONObject command,long fileId)throws Exception{
        String id=api.post("/api/remote",command).getString("command_id");
        for(int attempt=0;attempt<20;attempt++){
            Thread.sleep(250);
            JSONObject state=api.get("/api/remote");
            if(confirmed(state,id,fileId))return state;
        }
        throw new IllegalStateException("未收到电脑确认，请检查手机遥控设置和电脑播放状态");
    }

    static boolean confirmed(JSONObject state,String id,long fileId){
        JSONObject ack=state.optJSONObject("last_command");
        if(ack==null||!id.equals(ack.optString("id")))return false;
        if(!ack.optBoolean("ok"))throw new IllegalStateException(ack.optString("error","电脑未执行命令"));
        if(state.optLong("file_id")!=fileId)throw new IllegalStateException("电脑播放的视频已切换");
        return true;
    }
}
