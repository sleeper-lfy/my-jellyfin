package net.lumen.media;

import android.os.Handler;
import android.view.KeyEvent;
import java.util.HashMap;
import java.util.Map;

/** Only delay a single input when the user assigned a double gesture to it. */
final class StickDoubleTap {
    static final int WINDOW_MS=300;
    static boolean supported(int code){
        return code==KeyEvent.KEYCODE_BUTTON_THUMBL||code==KeyEvent.KEYCODE_BUTTON_THUMBR
            ||(code<=-1&&code>=-14&&!ControllerBindings.trigger(code));
    }
    static int virtual(int code){return -1000-code;}
    private final Handler handler;
    private final Map<ControllerChords.Key,Tap> pending=new HashMap<>();
    private static final class Tap {
        boolean released;
        Runnable timeout;
    }
    StickDoubleTap(Handler handler){this.handler=handler;}
    void clear(){
        for(Tap tap:pending.values())handler.removeCallbacks(tap.timeout);
        pending.clear();
    }
    void up(ControllerChords.Key key,boolean cancelled){
        Tap tap=pending.get(key);
        if(tap==null)return;
        if(cancelled){
            handler.removeCallbacks(tap.timeout);
            pending.remove(key);
        }else tap.released=true;
    }
    void down(ControllerChords.Key key,java.util.function.Consumer<Boolean> single,Runnable twice){
        Tap first=pending.get(key);
        if(first!=null){
            if(first.released){
                handler.removeCallbacks(first.timeout);
                pending.remove(key);
                twice.run();
            }
            return;
        }
        Tap tap=new Tap();
        tap.timeout=()->{
            pending.remove(key);
            single.accept(!tap.released);
        };
        pending.put(key,tap);
        handler.postDelayed(tap.timeout,WINDOW_MS);
    }
}
