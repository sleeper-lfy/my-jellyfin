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
    private int page, navigation;
    boolean manual;
    private int capacity(){return items.size()>7?5:7;}
    private int pages(){return Math.max(1,(items.size()+capacity()-1)/capacity());}
    private int start(){return page*capacity();}
    private int visible(){return Math.min(capacity(),items.size()-start());}
    int sectors(){return 1+visible()+(pages()>1?2:0);}
    void move(int delta){
        navigation=0;
        index=Math.floorMod(index+delta,items.size()+1);
        page=index==0?0:(index-1)/capacity();
    }
    private int slot(){
        return navigation!=0?visible()+(navigation>0?1:2):index==0?0:index-start();
    }
    boolean select(int sector){
        if(sector<0||sector>=sectors())return false;
        manual=true;
        if(sector==slot())return false;
        navigation=sector<=visible()?0:sector==visible()+1?1:-1;
        index=navigation!=0||sector==0?0:start()+sector;
        return true;
    }
    boolean turnPage(){
        if(navigation==0)return false;
        page=Math.floorMod(page+navigation,pages());
        navigation=0;
        index=start()+1;
        return true;
    }
    BookmarkWheel wheel(){
        ArrayList<String> labels=new ArrayList<>();
        labels.add("＋ 保存");
        for(int i=0;i<visible();i++)labels.add(VrCinemaOverlay.clock(items.get(start()+i).ms()/1000));
        if(pages()>1){labels.add("下一页");labels.add("上一页");}
        String heading=navigation!=0?labels.get(slot()):index==0?"保存当前时间点":title().trim().isEmpty()?"书签 "+index:title();
        String time=navigation!=0?(navigation>0?"→":"←"):index==0?"＋":labels.get(slot());
        String info=pages()>1?"书签  "+(page+1)+" / "+pages()+" 页":"书签  "+items.size();
        return new BookmarkWheel(labels,slot(),heading,time,info);
    }
    long position(){return items.get(index-1).ms();}
    String title(){return items.get(index-1).title();}
}
