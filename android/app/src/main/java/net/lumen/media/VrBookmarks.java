package net.lumen.media;

import java.util.ArrayList;
import java.util.Comparator;
import org.json.JSONArray;
import org.json.JSONObject;

/** Slot zero saves the current time. Other slots are chronological seek targets. */
final class VrBookmarks {
    private record Mark(long ms,String title) {}
    final ArrayList<Mark> items=new ArrayList<>();
    int index;
    boolean ready;

    void load(JSONArray marks){
        for(int i=0;i<marks.length();i++){
            JSONObject mark=marks.optJSONObject(i);
            if(mark==null)continue;
            double seconds=mark.optDouble("position",-1);
            if(!Double.isFinite(seconds)||seconds<0)continue;
            String title=mark.optString("title","").replace('\n',' ').replace('\r',' ');
            items.add(new Mark(Math.round(seconds*1000),title.startsWith("VR ")? "":title));
        }
        items.sort(Comparator.comparingLong(Mark::ms));
        ready=true;
    }
    void move(int delta){index=Math.floorMod(index+delta,items.size()+1);}
    long position(){return items.get(index-1).ms();}
    String title(){return items.get(index-1).title();}
}
