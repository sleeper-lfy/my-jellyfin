package net.lumen.media;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.function.BooleanSupplier;

/** Locate a neighbour in the current server list without retaining a whole media library. */
final class VideoNavigator {
    static final class Target {
        final long id,fileId;
        final int position;
        Target(long id,long fileId,int position){this.id=id;this.fileId=fileId;this.position=position;}
    }
    static Target adjacent(Api api,long current,int direction,String path,int hint,BooleanSupplier cancelled)throws Exception{
        return adjacent(api,current,0,direction,path,hint,cancelled);
    }
    static Target adjacent(Api api,long current,long currentFile,int direction,String path,int hint,BooleanSupplier cancelled)throws Exception{
        if(direction!=1&&direction!=-1)throw new IllegalArgumentException("Invalid navigation direction");
        boolean files=path.startsWith("/api/other-videos?");
        if(!(files||path.startsWith("/api/works?")||path.startsWith("/api/recommendations?")||path.startsWith("/api/discover?")))throw new IllegalArgumentException("Invalid media list");
        if(hint>=0){
            int offset=Math.max(0,hint-1);JSONArray rows=api.get(path+"&offset="+offset+"&limit=3").getJSONArray("items");
            if(cancelled.getAsBoolean())return null;
            for(int i=0;i<rows.length();i++)if(matches(rows.getJSONObject(i),files,current,currentFile)){
                int next=i+direction;
                if(next>=0&&next<rows.length()){
                    Target candidate=target(rows.getJSONObject(next),files,offset+next);
                    if(candidate!=null)return candidate;
                }
            }
        }
        Target previous=null;boolean found=false;int offset=0;
        while(!cancelled.getAsBoolean()){
            JSONObject page=api.get(path+"&offset="+offset+"&limit=100");JSONArray rows=page.getJSONArray("items");
            if(cancelled.getAsBoolean())return null;
            for(int i=0;i<rows.length();i++){
                JSONObject row=rows.getJSONObject(i);
                if(matches(row,files,current,currentFile)){if(direction<0)return previous;found=true;}
                else {
                    Target candidate=target(row,files,offset+i);
                    if(candidate!=null){if(found)return candidate;previous=candidate;}
                }
            }
            offset+=rows.length();if(rows.length()==0||offset>=page.optInt("total",offset))return null;
        }
        return null;
    }
    private static boolean matches(JSONObject row,boolean files,long workId,long fileId){
        return files?row.optLong("file_id")==fileId:row.optLong("id")==workId;
    }
    private static Target target(JSONObject row,boolean files,int position){
        long id=row.optLong(files?"work_id":"id"),fileId=files?row.optLong("file_id"):0;
        return id>0&&(files?fileId>0:row.optInt("file_count",1)>0)?new Target(id,fileId,position):null;
    }
}
