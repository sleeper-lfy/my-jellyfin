package net.lumen.media;

import android.content.SharedPreferences;
import android.os.Handler;
import android.view.KeyEvent;
import java.util.function.Consumer;

/** A small VR-only layer. Normal playback retains the user's existing mappings. */
final class CompactRemote {
    enum Input { OPEN, PRIMARY, SECONDARY, DOUBLE, MARK, LONG }
    private final Handler handler;
    private final SharedPreferences prefs;
    private final Consumer<Input> sink;
    java.util.function.Function<KeyEvent,Runnable> doubleBinding=e->null;
    private Runnable customDouble;
    private int held=-1, device, pending=-1, pendingDevice;
    private boolean fired, twice;
    private final Runnable click=this::flush;
    private final Runnable hold=this::longPress;

    CompactRemote(Handler handler,SharedPreferences prefs,Consumer<Input> sink){
        this.handler=handler;this.prefs=prefs;this.sink=sink;
    }
    int mode(){return prefs.getInt("mode",0);}
    int button(int index){return prefs.getInt("button"+index,index==0?KeyEvent.KEYCODE_DPAD_CENTER:KeyEvent.KEYCODE_BUTTON_B);}
    void stopHold(){handler.removeCallbacks(hold);}
    void reset(){
        handler.removeCallbacks(click);handler.removeCallbacks(hold);
        held=pending=-1;fired=twice=false;
    }
    private void flush(){
        handler.removeCallbacks(click);
        int button=pending;pending=-1;
        if(button>=0)sink.accept(button==0?Input.PRIMARY:Input.SECONDARY);
    }
    private void longPress(){
        if(held<0)return;
        fired=true;sink.accept(Input.LONG);
    }
    boolean handle(KeyEvent event){
        int mode=mode(),code=event.getKeyCode();
        if(mode==0)return false;
        int index=code==button(0)?0:mode==2&&code==button(1)?1:-1;
        if(index<0)return false;
        int id=event.getDeviceId();
        if(event.getAction()==KeyEvent.ACTION_DOWN){
            if(event.getRepeatCount()!=0||held>=0)return true;
            twice=pending==index&&pendingDevice==id;
            if(twice){handler.removeCallbacks(click);pending=-1;}else flush();
            customDouble=doubleBinding.apply(event);
            held=index;device=id;fired=false;
            handler.postDelayed(hold,prefs.getInt("hold",1200));
        }else if(event.getAction()==KeyEvent.ACTION_UP&&held==index&&device==id){
            handler.removeCallbacks(hold);held=-1;
            if(!event.isCanceled()&&!fired){
                if(twice&&customDouble!=null)customDouble.run();
                else if(twice)sink.accept(index==0?Input.DOUBLE:Input.MARK);
                else if(mode==2&&index==0&&customDouble==null)sink.accept(Input.PRIMARY);
                else{pending=index;pendingDevice=id;handler.postDelayed(click,customDouble==null?280:StickDoubleTap.WINDOW_MS);}
            }
        }
        return true;
    }
}
