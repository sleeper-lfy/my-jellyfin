package net.lumen.media;

import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONException;
import org.json.JSONObject;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Map;

/** Stores only an unsent position, scoped to its server and file. Viewing time is never replayed. */
final class ProgressRecovery {
    private static final int MAX_RECORDS=100;

    static final class Session {
        final long fileId;
        final String id,identity;
        String revision;

        Session(long fileId,JSONObject response){
            this.fileId=fileId;
            id=response.optString("session_id");
            identity=response.optString("identity");
            revision=response.optString("revision");
        }
    }

    private static SharedPreferences store(Context context){return context.getSharedPreferences("pending-playback-progress",0);}

    private static String prefix(Connection connection){
        try{
            byte[] bytes=MessageDigest.getInstance("SHA-256").digest((connection.base+'\n'+connection.token).getBytes(StandardCharsets.UTF_8));
            return android.util.Base64.encodeToString(bytes,android.util.Base64.NO_WRAP)+":";
        }catch(NoSuchAlgorithmException impossible){throw new AssertionError(impossible);}
    }

    static synchronized void remember(Context context,Connection connection,Session session,double position,boolean completed){
        if(session.revision.isEmpty()||session.identity.isEmpty())return;
        SharedPreferences storage=store(context);
        try{
            JSONObject entry=new JSONObject().put("file_id",session.fileId).put("position",position).put("completed",completed)
                .put("revision",session.revision).put("identity",session.identity).put("session",session.id).put("saved",System.currentTimeMillis());
            String key=prefix(connection)+session.fileId;
            SharedPreferences.Editor edit=storage.edit().putString(key,entry.toString());
            Map<String,?> entries=storage.getAll();
            if(!entries.containsKey(key)&&entries.size()>=MAX_RECORDS){
                String oldest=null;
                long saved=Long.MAX_VALUE;
                for(Map.Entry<String,?> value:entries.entrySet()){
                    long time;
                    try{time=new JSONObject(value.getValue().toString()).optLong("saved");}
                    catch(JSONException invalid){time=0;}
                    if(time<saved){oldest=value.getKey();saved=time;}
                }
                if(oldest!=null)edit.remove(oldest);
            }
            edit.commit();
        }catch(JSONException ignored){}
    }

    static synchronized void acknowledge(Context context,Connection connection,Session session,JSONObject response){
        String revision=response.optString("revision");
        if(revision.isEmpty())return;
        session.revision=revision;
        SharedPreferences storage=store(context);
        String key=prefix(connection)+session.fileId;
        try{
            String saved=storage.getString(key,null);
            if(saved!=null&&session.id.equals(new JSONObject(saved).optString("session")))storage.edit().remove(key).commit();
        }catch(JSONException ignored){}
    }

    static void flush(Context context,Api api){
        SharedPreferences storage=store(context);
        String server=prefix(api.connection);
        for(Map.Entry<String,?> entry:storage.getAll().entrySet()){
            if(!entry.getKey().startsWith(server)||!(entry.getValue() instanceof String))continue;
            String saved=(String)entry.getValue();
            try{
                JSONObject payload=new JSONObject(saved);
                payload.remove("session");payload.remove("saved");
                if(api.post("/api/playback/recover",payload).optBoolean("ok"))removeIfSame(storage,entry.getKey(),saved);
            }catch(Api.StatusException failure){
                if(failure.status==400){removeIfSame(storage,entry.getKey(),saved);continue;}
                return;
            }catch(JSONException invalid){removeIfSame(storage,entry.getKey(),saved);}
            catch(Exception unavailable){return;}
        }
    }

    private static synchronized void removeIfSame(SharedPreferences storage,String key,String saved){
        if(saved.equals(storage.getString(key,null)))storage.edit().remove(key).commit();
    }
}
