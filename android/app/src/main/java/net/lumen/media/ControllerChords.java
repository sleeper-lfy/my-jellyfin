package net.lumen.media;

import android.os.Handler;
import android.view.KeyEvent;
import android.view.ViewConfiguration;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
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
        boolean used, soloTimeline, triggerPrefix;
        CompactRemote preset;
        Press(KeyEvent down,Repeat repeat,boolean captured){this.down=down;this.repeat=repeat;this.captured=captured;}
    }

    private final ControllerBindings bindings;
    private final Handler handler;
    private final Consumer<ControllerBindings.Action> dispatch;
    private final Map<Key,Press> pressed=new LinkedHashMap<>();
    // Unmapped buttons and axes still disqualify a solitary long press on the same remote.
    // Some remotes emit KEY_UP just before the first axis event.
    private final Set<String> earlyRelease=new HashSet<>();
    private final Map<Key,Runnable> pendingUps=new LinkedHashMap<>();
    void allowEarlyRelease(String prefix){earlyRelease.add(prefix);}
    void resetEarlyRelease(){earlyRelease.clear();}
    private final Set<Key> physicalInputs=new HashSet<>();

    ControllerChords(ControllerBindings bindings,Handler handler,Consumer<ControllerBindings.Action> dispatch){
        this.bindings=bindings;this.handler=handler;this.dispatch=dispatch;
    }

    boolean key(Key key,KeyEvent event,boolean vr,Consumer<KeyEvent> single){
        return key(key,event,vr,single,null);
    }

    boolean key(Key key,KeyEvent event,boolean vr,Consumer<KeyEvent> single,CompactRemote preset){
        if(event.getAction()==KeyEvent.ACTION_UP){
            Press current=pressed.get(key);
            if(current!=null&&current.preset!=null)current.preset.stopHold();
            if(current!=null&&current.down!=null&&!current.used&&!event.isCanceled()
                    &&earlyRelease.contains(key.descriptor+":"+key.code)){
                if(!pendingUps.containsKey(key)){
                    KeyEvent up=new KeyEvent(event);
                    Runnable finish=()->{
                        pendingUps.remove(key);
                        finishKey(key,up,vr,single);
                    };
                    pendingUps.put(key,finish);
                    handler.postDelayed(finish,160);
                }
                return true;
            }
            return finishKey(key,event,vr,single);
        }
        if(event.getAction()!=KeyEvent.ACTION_DOWN)return false;
        for(Runnable pending:new java.util.ArrayList<>(pendingUps.values())){
            handler.removeCallbacks(pending);
            pending.run();
        }
        Press existing=pressed.get(key);
        if(existing!=null){
            if(!existing.captured||event.getRepeatCount()>0)return true;
            // A device may have delivered the key-up to the capture dialog as it closed.
            pressed.remove(key);
        }
        boolean prefix=bindings.isChordPrefix(key.descriptor,key.code,vr);
        if(event.getRepeatCount()>0)return prefix;

        boolean alone=vr&&noteInput(key);
        if(matchSecond(key,vr))return true;
        if(prefix){
            Press press=new Press(new KeyEvent(event),null,false);
            if(preset!=null&&preset.handle(event))press.preset=preset;
            press.soloTimeline=alone&&key.code()==KeyEvent.KEYCODE_DPAD_CENTER
                &&bindings.custom(key.descriptor(),key.code(),true)==null;
            pressed.put(key,press);
        }
        return prefix;
    }

    private boolean finishKey(Key key,KeyEvent event,boolean vr,Consumer<KeyEvent> single){
        Press released=release(key);
        if(released==null)return false;
        if(released.preset!=null){
            if(!released.used)released.preset.handle(event);
            return true;
        }
        if(released.down!=null&&!released.used&&!event.isCanceled()){
            if(vr&&released.soloTimeline
                &&event.getEventTime()-released.down.getEventTime()>=ViewConfiguration.getLongPressTimeout()){
                dispatch.accept(ControllerBindings.Action.VR_TIMELINE);
            }else{
                single.accept(released.down);
                single.accept(event);
            }
        }
        return true;
    }

    Consumer<Key> triggerTap;
    boolean direction(Key key,boolean down,boolean vr){
        if(!down){
            Press press=release(key);
            if(press!=null&&press.triggerPrefix&&!press.used){
                if(triggerTap!=null){triggerTap.accept(key);return true;}
                ControllerBindings.Action single=bindings.resolve(key.descriptor,key.code,vr);
                if(single!=null)dispatch.accept(single);
            }
            return press!=null;
        }
        if(vr)noteInput(key);
        if(pressed.containsKey(key)||matchSecond(key,vr))return true;
        if(ControllerBindings.trigger(key.code)&&bindings.isChordPrefix(key.descriptor,key.code,vr)){
            Press press=new Press(null,null,false);
            press.triggerPrefix=true;
            pressed.put(key,press);
            return true;
        }
        return false;
    }

    private boolean noteInput(Key key){
        boolean alone=true;
        for(Key other:physicalInputs){
            if(!other.equals(key)&&other.sameDevice(key)){
                alone=false;
                Press press=pressed.get(other);
                if(press!=null)press.soloTimeline=false;
            }
        }
        physicalInputs.add(key);
        return alone;
    }

    private Press release(Key key){
        physicalInputs.remove(key);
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
            if(entry.getValue().down!=null||entry.getValue().triggerPrefix){
                ControllerBindings.Chord chord=new ControllerBindings.Chord(candidate.code,key.code);
                ControllerBindings.Action match=candidate.sameDevice(key)
                    ?bindings.resolveChord(key.descriptor,chord,vr)
                    :bindings.pairedChord(ControllerBindings.pairScope(candidate.descriptor,key.descriptor),chord,vr);
                if(match!=null){first=candidate;action=match;}
            }
        }
        if(first!=null){
            Press modifier=pressed.get(first);
            modifier.used=true;
            if(modifier.preset!=null)modifier.preset.reset();
            Runnable pending=pendingUps.remove(first);
            if(pending!=null){
                handler.removeCallbacks(pending);
                release(first);
            }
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
        for(Runnable pending:pendingUps.values())handler.removeCallbacks(pending);
        pendingUps.clear();
        for(Press press:pressed.values())if(press.repeat!=null)press.repeat.stop();
        pressed.clear();
        physicalInputs.clear();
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
