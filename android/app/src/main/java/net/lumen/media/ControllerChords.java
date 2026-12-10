package net.lumen.media;

import android.os.Handler;
import android.view.KeyEvent;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Consumer;

/** Holds a potential modifier until release, so playing a chord cannot also run its single-key actions. */
final class ControllerChords {
    record Key(int deviceId,String descriptor,int code){
        boolean sameDevice(Key other){return deviceId==other.deviceId&&descriptor.equals(other.descriptor);}
    }

    private static final class Press {
        final KeyEvent down;
        final Repeat repeat;
        final boolean captured;
        boolean used;
        Press(KeyEvent down,Repeat repeat,boolean captured){this.down=down;this.repeat=repeat;this.captured=captured;}
    }

    private final ControllerBindings bindings;
    private final Handler handler;
    private final Consumer<ControllerBindings.Action> dispatch;
    private final Map<Key,Press> pressed=new LinkedHashMap<>();

    ControllerChords(ControllerBindings bindings,Handler handler,Consumer<ControllerBindings.Action> dispatch){
        this.bindings=bindings;this.handler=handler;this.dispatch=dispatch;
    }

    boolean key(Key key,KeyEvent event,boolean vr,Consumer<KeyEvent> single){
        if(event.getAction()==KeyEvent.ACTION_UP){
            Press released=release(key);
            if(released==null)return false;
            if(released.down!=null&&!released.used&&!event.isCanceled()){
                single.accept(released.down);
                single.accept(event);
            }
            return true;
        }
        if(event.getAction()!=KeyEvent.ACTION_DOWN)return false;
        Press existing=pressed.get(key);
        if(existing!=null){
            if(!existing.captured||event.getRepeatCount()>0)return true;
            // A device may have delivered the key-up to the capture dialog as it closed.
            pressed.remove(key);
        }
        boolean prefix=bindings.isChordPrefix(key.descriptor,key.code,vr);
        if(event.getRepeatCount()>0)return prefix;

        if(matchSecond(key,vr))return true;
        if(prefix)pressed.put(key,new Press(new KeyEvent(event),null,false));
        return prefix;
    }

    boolean direction(Key key,boolean down,boolean vr){
        if(!down)return release(key)!=null;
        return pressed.containsKey(key)||matchSecond(key,vr);
    }

    private Press release(Key key){
        Press released=pressed.remove(key);
        if(released!=null){
            if(released.repeat!=null)released.repeat.stop();
            for(Press press:pressed.values())if(press.repeat!=null&&press.repeat.first.equals(key))press.repeat.stop();
        }
        return released;
    }

    private boolean matchSecond(Key key,boolean vr){
        Key first=null;
        ControllerBindings.Action action=null;
        // If several modifiers are held, the most recently pressed matching one wins.
        for(Map.Entry<Key,Press> entry:pressed.entrySet()){
            Key candidate=entry.getKey();
            if(entry.getValue().down!=null&&candidate.sameDevice(key)){
                ControllerBindings.Action match=bindings.resolveChord(key.descriptor,new ControllerBindings.Chord(candidate.code,key.code),vr);
                if(match!=null){first=candidate;action=match;}
            }
        }
        if(first!=null){
            pressed.get(first).used=true;
            Repeat repeat=action.repeatable?new Repeat(first,action):null;
            pressed.put(key,new Press(null,repeat,false));
            dispatch.accept(action);
            if(repeat!=null&&!repeat.stopped)handler.postDelayed(repeat,action.pans()?240:450);
            return true;
        }
        return false;
    }

    void suppressCaptured(Key first,Key second){
        pressed.put(first,new Press(null,null,true));
        pressed.put(second,new Press(null,null,true));
    }

    void clear(){
        for(Press press:pressed.values())if(press.repeat!=null)press.repeat.stop();
        pressed.clear();
    }

    private final class Repeat implements Runnable {
        final Key first;
        final ControllerBindings.Action action;
        boolean stopped;
        Repeat(Key first,ControllerBindings.Action action){this.first=first;this.action=action;}
        void stop(){stopped=true;handler.removeCallbacks(this);}
        @Override public void run(){
            if(stopped)return;
            dispatch.accept(action);
            if(!stopped)handler.postDelayed(this,action.repeatMs());
        }
    }
}
