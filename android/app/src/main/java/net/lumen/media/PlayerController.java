package net.lumen.media;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.hardware.input.InputManager;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Predicate;

/** Bluetooth HID/gamepads and AVRCP media controls share one action/mapping path. */
final class PlayerController {
    interface Host { default void compact(CompactRemote.Input input){} void action(ControllerBindings.Action action); void seek(long position); default boolean vrActive(){return false;} }
    private final Activity activity;
    private final Host host;
    private final CompactRemote compact;
    private final SharedPreferences remotePrefs;
    private float sensitivity,deadZone;
    private boolean invertY;
    private void reloadTuning(){
        deadZone=remotePrefs.getInt("deadzone",35)/100f;
        sensitivity=remotePrefs.getInt("sensitivity",100)/100f;
        invertY=remotePrefs.getBoolean("invertY",false);
    }
    private final ControllerBindings bindings=new ControllerBindings();
    private final SharedPreferences preferences;
    private final MediaSession session;
    private final MediaSession.Callback transport;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private final StickDoubleTap doubleTap=new StickDoubleTap(handler);
    private boolean captureDouble;
    private final ControllerChords chords;
    private final InputManager inputs;
    private final InputManager.InputDeviceListener deviceListener=new InputManager.InputDeviceListener(){
        @Override public void onInputDeviceAdded(int id){}
        @Override public void onInputDeviceChanged(int id){}
        @Override public void onInputDeviceRemoved(int id){
            clearHeld();
            if(captureFirst!=null&&captureFirst.deviceId()==id)resetCaptureFirst();
        }
    };
    private final Map<String,Integer> directions=new HashMap<>();
    private final Map<String,ControllerBindings.Action> held=new HashMap<>();
    private final Map<String,Long> repeats=new HashMap<>();
    private boolean active;
    private AlertDialog captureDialog;
    private ControllerBindings.Action capture;
    private TextView captureInfo;
    private boolean captureCombination, firstReleased;
    private ControllerChords.Key captureFirst;
    private String title="";
    private long metadataDuration=-1;
    private final Runnable repeatMotion=new Runnable(){public void run(){
        if(!active||captureDialog!=null)return;
        for(ControllerBindings.Action action:held.values())if(action.repeatable)host.action(action);
        if(!held.isEmpty())handler.postDelayed(this,250);
    }};

    PlayerController(Activity activity,Host host){
        this.activity=activity;this.host=host;preferences=activity.getSharedPreferences("controller_bindings",0);
        remotePrefs=activity.getSharedPreferences("vr_remote",0);
        compact=new CompactRemote(handler,remotePrefs,host::compact);
        compact.doubleBinding=event->{
            ControllerBindings.Action twice=bindings.custom(device(event),StickDoubleTap.virtual(event.getKeyCode()),true);
            return twice==null?null:()->host.action(twice);
        };
        reloadTuning();
        chords=new ControllerChords(bindings,handler,host::action);
        chords.triggerTap=key->{
            ControllerBindings.Action single=bindings.resolve(key.descriptor(),key.code(),host.vrActive());
            ControllerBindings.Action twice=bindings.custom(key.descriptor(),StickDoubleTap.virtual(key.code()),host.vrActive());
            if(twice==null){if(single!=null)host.action(single);return;}
            doubleTap.down(key,held->{if(single!=null)host.action(single);},()->host.action(twice));
            doubleTap.up(key,false);
        };
        inputs=activity.getSystemService(InputManager.class);
        if(inputs!=null)inputs.registerInputDeviceListener(deviceListener,handler);
        loadMappings();
        session=new MediaSession(activity,"Lumen playback");
        session.setFlags(MediaSession.FLAG_HANDLES_MEDIA_BUTTONS|MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS);
        transport=new MediaSession.Callback(){
            @Override public boolean onMediaButtonEvent(Intent intent){
                KeyEvent event=intent.getParcelableExtra(Intent.EXTRA_KEY_EVENT);
                return event!=null&&key(event);
            }
            @Override public void onPlay(){mediaKey(KeyEvent.KEYCODE_MEDIA_PLAY);}
            @Override public void onPause(){mediaKey(KeyEvent.KEYCODE_MEDIA_PAUSE);}
            @Override public void onStop(){mediaKey(KeyEvent.KEYCODE_MEDIA_STOP);}
            @Override public void onFastForward(){mediaKey(KeyEvent.KEYCODE_MEDIA_FAST_FORWARD);}
            @Override public void onRewind(){mediaKey(KeyEvent.KEYCODE_MEDIA_REWIND);}
            @Override public void onSkipToNext(){mediaKey(KeyEvent.KEYCODE_MEDIA_NEXT);}
            @Override public void onSkipToPrevious(){mediaKey(KeyEvent.KEYCODE_MEDIA_PREVIOUS);}
            @Override public void onSeekTo(long position){if(active)host.seek(position);}
        };
        session.setCallback(transport,handler);
    }
    void clearHeld(){doubleTap.clear();compact.reset();chords.clear();held.clear();directions.clear();repeats.clear();handler.removeCallbacks(repeatMotion);}
    void active(boolean value){
        active=value;session.setActive(value);
        if(!value)clearHeld();
    }
    void state(boolean playing,boolean buffering,long position,long duration,String name){
        session.setPlaybackState(new PlaybackState.Builder()
            .setActions(PlaybackState.ACTION_PLAY|PlaybackState.ACTION_PAUSE|PlaybackState.ACTION_PLAY_PAUSE|
                PlaybackState.ACTION_STOP|PlaybackState.ACTION_FAST_FORWARD|PlaybackState.ACTION_REWIND|
                PlaybackState.ACTION_SKIP_TO_NEXT|PlaybackState.ACTION_SKIP_TO_PREVIOUS|PlaybackState.ACTION_SEEK_TO)
            .setState(buffering?PlaybackState.STATE_BUFFERING:playing?PlaybackState.STATE_PLAYING:PlaybackState.STATE_PAUSED,
                position,playing&&!buffering?1:0).build());
        if(!title.equals(name)||metadataDuration!=duration){
            title=name;metadataDuration=duration;session.setMetadata(new MediaMetadata.Builder().putString(MediaMetadata.METADATA_KEY_TITLE,name)
                .putLong(MediaMetadata.METADATA_KEY_DURATION,duration).build());
        }
    }
    private void mediaKey(int key){
        if(!active)return;
        if(captureDialog!=null){if(!captureCombination)assign("",key);return;}
        if(panel!=null)return;
        singleKey(new KeyEvent(KeyEvent.ACTION_DOWN,key),event->false);
        singleKey(new KeyEvent(KeyEvent.ACTION_UP,key),event->false);
    }
    private static boolean media(int code){
        return code==79||code>=85&&code<=91||code==126||code==127||code==130;
    }
    private String device(KeyEvent event){return media(event.getKeyCode())?"":descriptor(event.getDevice());}
    private static String descriptor(InputDevice device){return device==null?"":device.getDescriptor();}
    private static ControllerChords.Key rawKey(KeyEvent event){return new ControllerChords.Key(event.getDeviceId(),descriptor(event.getDevice()),event.getKeyCode());}
    boolean key(KeyEvent event){return key(event,ignored->false);}
    boolean key(KeyEvent event,Predicate<KeyEvent> shortcut){
        if(!active)return shortcut.test(event);
        if(captureDialog!=null)return captureKey(event);
        if(panel!=null)return true;
        boolean vr=host.vrActive();
        if(chords.key(rawKey(event),event,vr,key->singleKey(key,shortcut),vr?compact:null))return true;
        return (vr&&compact.handle(event))||singleKey(event,shortcut);
    }
    private boolean singleKey(KeyEvent event,Predicate<KeyEvent> shortcut){
        int code=event.getKeyCode();String device=device(event);
        boolean vr=host.vrActive();
        if(StickDoubleTap.supported(code)){
            ControllerBindings.Action twice=bindings.custom(device,StickDoubleTap.virtual(code),vr);
            if(twice!=null){
                ControllerChords.Key key=rawKey(event);
                if(event.getAction()==KeyEvent.ACTION_UP)doubleTap.up(key,event.isCanceled());
                else if(event.getAction()==KeyEvent.ACTION_DOWN&&event.getRepeatCount()==0){
                    ControllerBindings.Action single=bindings.resolve(device,code,vr);
                    doubleTap.down(key,held->{if(single!=null)host.action(single);},()->host.action(twice));
                }
                return true;
            }
        }
        ControllerBindings.Action action=bindings.custom(device,code,vr);
        if(action==null){
            if(shortcut.test(event))return true;
            action=bindings.resolve(device,code,vr);
        }
        if(action==null)return false;
        String identity=event.getDeviceId()+":"+code;
        if(event.getAction()==KeyEvent.ACTION_DOWN){
            long now=SystemClock.uptimeMillis();
            if(event.getRepeatCount()==0||(action.repeatable&&repeats.containsKey(identity)&&now-repeats.get(identity)>=action.repeatMs())){
                repeats.put(identity,now);host.action(action);
            }
        }else if(event.getAction()==KeyEvent.ACTION_UP)repeats.remove(identity);
        return true;
    }
    private static final int[][] AXES={
        {MotionEvent.AXIS_LTRIGGER,0,ControllerBindings.TRIGGER_LEFT},
        {MotionEvent.AXIS_RTRIGGER,0,ControllerBindings.TRIGGER_RIGHT},
        {MotionEvent.AXIS_RX,ControllerBindings.RIGHT_LEFT,ControllerBindings.RIGHT_RIGHT},
        {MotionEvent.AXIS_RY,ControllerBindings.RIGHT_UP,ControllerBindings.RIGHT_DOWN},
        {MotionEvent.AXIS_X,ControllerBindings.STICK_LEFT,ControllerBindings.STICK_RIGHT},
        {MotionEvent.AXIS_Y,ControllerBindings.STICK_UP,ControllerBindings.STICK_DOWN},
        {MotionEvent.AXIS_Z,ControllerBindings.RIGHT_LEFT,ControllerBindings.RIGHT_RIGHT},
        {MotionEvent.AXIS_RZ,ControllerBindings.RIGHT_UP,ControllerBindings.RIGHT_DOWN},
        {MotionEvent.AXIS_HAT_X,ControllerBindings.HAT_LEFT,ControllerBindings.HAT_RIGHT},
        {MotionEvent.AXIS_HAT_Y,ControllerBindings.HAT_UP,ControllerBindings.HAT_DOWN},
    };
    boolean motion(MotionEvent event){
        boolean controllerAxis=event.isFromSource(InputDevice.SOURCE_JOYSTICK)
            ||event.isFromSource(InputDevice.SOURCE_GAMEPAD)||event.isFromSource(InputDevice.SOURCE_DPAD);
        if((!active&&captureDialog==null)||!controllerAxis)return false;
        if(event.getActionMasked()==MotionEvent.ACTION_CANCEL){clearHeld();return true;}
        if(event.getActionMasked()!=MotionEvent.ACTION_MOVE)return false;
        boolean handled=false,learning=captureDialog!=null;
        int deviceId=event.getDeviceId(),history=event.getHistorySize();
        String device=descriptor(event.getDevice());
        for(int sample=0;sample<=history;sample++){
            for(int[] axis:AXES){
                float value=sample==history?event.getAxisValue(axis[0]):event.getHistoricalAxisValue(axis[0],sample);
                handled|=axis(deviceId,device,axis[0],axis[1],axis[2],value,learning);
            }
        }
        return handled||learning;
    }
    private boolean axis(int deviceId,String device,int axis,int negative,int positive,float value,boolean learning){
        if(negative==ControllerBindings.STICK_LEFT||negative==ControllerBindings.STICK_UP||
           negative==ControllerBindings.RIGHT_LEFT||negative==ControllerBindings.RIGHT_UP){
            if(invertY&&(negative==ControllerBindings.STICK_UP||negative==ControllerBindings.RIGHT_UP))value=-value;
            if(Math.abs(value)<=deadZone)value=0;
            else value*=sensitivity;
        }
        String identity=deviceId+":"+axis;
        int before=directions.getOrDefault(identity,0),after=ControllerBindings.direction(value,before);
        if(after==before)return after!=0;
        directions.put(identity,after);
        if(before!=0){
            int previousCode=before<0?negative:positive;
            ControllerChords.Key previous=new ControllerChords.Key(deviceId,device,previousCode);
            if(learning&&previous.equals(captureFirst))firstReleased=true;
            chords.direction(previous,false,host.vrActive());
            doubleTap.up(previous,false);
            held.remove(identity);
        }
        if(after==0)return true;
        int code=after<0?negative:positive;
        if(code==0)return false;
        ControllerChords.Key key=new ControllerChords.Key(deviceId,device,code);
        if(learning){
            if(captureDialog!=null){
                if(captureCombination){
                    if(captureFirst==null)beginChord(key);
                    else captureSecond(key);
                }
                else assign(device,code);
            }
            return true;
        }
        if(chords.direction(key,true,host.vrActive()))return true;
        ControllerBindings.Action action=bindings.resolve(device,code,host.vrActive());
        ControllerBindings.Action twice=StickDoubleTap.supported(code)
            ?bindings.custom(device,StickDoubleTap.virtual(code),host.vrActive()):null;
        if(twice!=null){
            doubleTap.down(key,stillHeld->{
                if(action==null)return;
                if(stillHeld)startAxis(identity,action);
                else host.action(action);
            },()->host.action(twice));
            return true;
        }
        if(action==null)return false;
        return startAxis(identity,action);
    }
    private boolean startAxis(String identity,ControllerBindings.Action action){
        host.action(action);held.put(identity,action);
        handler.removeCallbacks(repeatMotion);handler.postDelayed(repeatMotion,450);
        return true;
    }
    private ControllerMappingPanel panel;
    private void loadMappings(){
        bindings.clear();
        chords.resetEarlyRelease();
        for(Map.Entry<String,?> entry:preferences.getAll().entrySet()){
            int separator=entry.getKey().lastIndexOf(':');
            if(separator<0)continue;
            ControllerBindings.Action action=ControllerBindings.parse(String.valueOf(entry.getValue()));
            if(action==null)continue;
            String device=entry.getKey().substring(0,separator),key=entry.getKey().substring(separator+1);
            ControllerBindings.Chord chord=ControllerBindings.Chord.parse(key);
            if(chord!=null){
                bindings.put(device,chord,action);
                String prefix=remotePrefs.getString("early:"+entry.getKey(),null);
                if(prefix!=null)chords.allowEarlyRelease(prefix);
            }
            else try{bindings.put(device,Integer.parseInt(key),action);}catch(NumberFormatException ignored){}
        }
    }
    void settings(){
        if(panel!=null)return;
        clearHeld();
        panel=new ControllerMappingPanel(activity,this,preferences);
        panel.show();
    }
    void panelClosed(ControllerMappingPanel closed){
        if(panel==closed){panel=null;clearHeld();}
    }
    private void refreshPanel(){if(panel!=null)panel.refresh();}
    String presetLabel(){
        return switch(compact.mode()){
            case 1 -> "单键";
            case 2 -> "双键";
            default -> "完整手柄";
        };
    }
    void removeBinding(String key){
        preferences.edit().remove(key).apply();
        remotePrefs.edit().remove("early:"+key).apply();
        loadMappings();
        refreshPanel();
    }
    void resetMappings(){
        new AlertDialog.Builder(activity).setMessage("清除所有自定义按键，恢复默认映射？")
            .setPositiveButton("恢复",(d,w)->{
                chords.resetEarlyRelease();bindings.clear();preferences.edit().clear().apply();remotePrefs.edit().clear().apply();
                reloadTuning();refreshPanel();
            }).setNegativeButton("取消",null).show();
    }
    static String bindingName(String stored){
        int split=stored.lastIndexOf(':');
        if(split<0)return null;
        String key=stored.substring(split+1);
        ControllerBindings.Chord chord=ControllerBindings.Chord.parse(key);
        if(chord!=null)return keyName(chord.first())+" + "+keyName(chord.second());
        try{return keyName(Integer.parseInt(key));}catch(NumberFormatException ignored){return null;}
    }
    void presets(){
        new AlertDialog.Builder(activity).setTitle("VR 控制方式")
            .setSingleChoiceItems(new String[]{"完整手柄 · 保留自定义映射","单键 · 单击菜单，双击播放暂停","双键 · 主键播放，副键菜单"},compact.mode(),(d,index)->{
                d.dismiss();
                if(index==0){remotePrefs.edit().putInt("mode",0).apply();refreshPanel();}
                else learnPreset(index,-1);
            }).setNegativeButton("取消",null).show();
    }
    private void learnPreset(int mode,int first){
        AlertDialog dialog=new AlertDialog.Builder(activity).setTitle(first<0?"按下主键":"按下另一个键作为副键")
            .setMessage("仅在 VR 播放时优先使用预设，原映射仍保留。长按回正或关闭菜单。菜单中转头选择，主键确认。双键模式下双击副键添加书签。")
            .setNegativeButton("取消",null).create();
        dialog.setOnKeyListener((d,code,event)->{
            if(code==KeyEvent.KEYCODE_BACK||code==KeyEvent.KEYCODE_HOME||code==KeyEvent.KEYCODE_POWER||code==0)return false;
            if(event.getAction()!=KeyEvent.ACTION_UP||event.isCanceled())return true;
            if(code==first){dialog.setMessage("两个按键不能相同，请按另一个按钮。");return true;}
            d.dismiss();
            if(mode==2&&first<0){learnPreset(mode,code);return true;}
            var edit=remotePrefs.edit().putInt("mode",mode).putInt("button0",mode==1?code:first);
            if(mode==2)edit.putInt("button1",code);
            edit.apply();refreshPanel();
            Toast.makeText(activity,"VR 预设已保存 · "+keyName(compact.button(0))+(mode==2?" / "+keyName(code):""),Toast.LENGTH_LONG).show();
            return true;
        });
        dialog.show();
    }
    void tuning(){
        String[] options={"低灵敏度","标准灵敏度","高灵敏度","上下反向 · "+(invertY?"已开启":"已关闭"),"长按 0.7 秒","长按 1.2 秒","长按 1.8 秒","摇杆死区 15%","摇杆死区 35%","摇杆死区 50%"};
        new AlertDialog.Builder(activity).setTitle("摇杆与预设按键").setItems(options,(d,index)->{
            var edit=remotePrefs.edit();
            if(index<3)edit.putInt("sensitivity",new int[]{80,100,140}[index]);
            else if(index==3)edit.putBoolean("invertY",!invertY);
            else if(index>=7)edit.putInt("deadzone",new int[]{15,35,50}[index-7]);
            else edit.putInt("hold",new int[]{700,1200,1800}[index-4]);
            edit.apply();reloadTuning();
        }).show();
    }
    void diagnose(){
        TextView info=new TextView(activity);info.setPadding(40,32,40,32);
        info.setText("按住按钮并推动摇杆，查看设备编号和实时输入。返回退出。");
        AlertDialog dialog=new AlertDialog(activity){
            String button="未按下",axes="";
            ControllerChords.Key modifier;
            @Override public boolean dispatchKeyEvent(KeyEvent event){
                if(event.getKeyCode()==KeyEvent.KEYCODE_BACK)return super.dispatchKeyEvent(event);
                modifier=event.getAction()==KeyEvent.ACTION_DOWN?rawKey(event):null;
                button=keyName(event.getKeyCode())+" · 设备 "+event.getDeviceId()+(event.getAction()==KeyEvent.ACTION_UP?" 已松开":" 按住");
                info.setText(button+"\n"+axes);return true;
            }
            @Override public boolean dispatchGenericMotionEvent(MotionEvent event){
                if(event.getActionMasked()!=MotionEvent.ACTION_MOVE)return super.dispatchGenericMotionEvent(event);
                StringBuilder values=new StringBuilder("摇杆设备 "+event.getDeviceId());
                for(int[] axis:AXES){
                    float value=event.getAxisValue(axis[0]);
                    if(modifier!=null&&Math.abs(value*sensitivity)>.65f){
                        int code=axis[value<0?1:2];
                        String device=descriptor(event.getDevice());
                        var chord=new ControllerBindings.Chord(modifier.code(),code);
                        var match=event.getDeviceId()==modifier.deviceId()?bindings.resolveChord(device,chord,true)
                            :bindings.pairedChord(ControllerBindings.pairScope(modifier.descriptor(),device),chord,true);
                        if(code!=0)values.append("\n").append(keyName(modifier.code())).append(" + ").append(keyName(code))
                            .append(" → ").append(match==null?"未绑定":match.label);
                    }
                    if(Math.abs(value)>.03f)values.append("\n").append(MotionEvent.axisToString(axis[0])).append("   ").append(Math.round(value*100)/100f);
                }
                axes=values.toString();info.setText(button+"\n"+axes);return true;
            }
        };
        dialog.setTitle("手柄输入诊断");dialog.setView(info);
        dialog.setButton(AlertDialog.BUTTON_NEGATIVE,"关闭",(d,w)->{});dialog.show();
    }
    void captureDouble(ControllerBindings.Action action){
        capture(action,false);
        captureDouble=true;
        captureDialog.setTitle("双击 · "+action.label);
        captureInfo.setText("按一次手柄按钮、扳机或推动摇杆即可绑定。播放时 300 毫秒内连按两次，摇杆同向连推两次（中间回中）。");
    }
    void capture(ControllerBindings.Action action){capture(action,false);}
    void capture(ControllerBindings.Action action,boolean combination){
        clearHeld();capture=action;captureCombination=combination;
        captureInfo=new TextView(activity);captureInfo.setPadding(32,24,32,24);resetCaptureFirst();
        captureDialog=new AlertDialog(activity){
            @Override public boolean dispatchKeyEvent(KeyEvent event){
                return captureKey(event)||super.dispatchKeyEvent(event);
            }
            @Override public boolean dispatchGenericMotionEvent(MotionEvent event){return motion(event)||super.dispatchGenericMotionEvent(event);}
        };
        captureDialog.setTitle("绑定 "+action.label);captureDialog.setView(captureInfo);
        captureDialog.setButton(AlertDialog.BUTTON_NEGATIVE,"取消",(d,w)->{});
        captureDialog.setOnDismissListener(d->{if(captureDialog==d){clearCapture();clearHeld();}});
        if(combination)captureDialog.setButton(AlertDialog.BUTTON_NEUTRAL,"重新录入",(d,w)->{});
        captureDialog.show();
        if(combination)captureDialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v->{
            clearHeld();resetCaptureFirst();
        });
    }
    private void resetCaptureFirst(){
        captureFirst=null;firstReleased=false;
        captureInfo.setText(captureCombination
            ?"按键和摇杆方向可按任意顺序录入。第一项松开后仍会保留，也可以录入两个按键。"
            :"按下要绑定的按键，或推动摇杆、按下扳机。HID 按设备保存，耳机媒体键使用通用映射。\n\n返回、主页和电源键由系统保留。");
    }
    private boolean captureKey(KeyEvent event){
        if(captureDialog==null)return false;
        int code=event.getKeyCode();
        if(code==KeyEvent.KEYCODE_UNKNOWN||code==KeyEvent.KEYCODE_BACK||code==KeyEvent.KEYCODE_HOME||code==KeyEvent.KEYCODE_POWER)return false;
        if(!captureCombination){
            if(event.getAction()==KeyEvent.ACTION_DOWN&&event.getRepeatCount()==0)assign(device(event),code);
            return true;
        }
        ControllerChords.Key key=rawKey(event);
        if(event.getAction()==KeyEvent.ACTION_UP&&key.equals(captureFirst))firstReleased=true;
        if(event.getAction()!=KeyEvent.ACTION_DOWN||event.getRepeatCount()!=0)return true;
        if(captureFirst==null){
            beginChord(key);
        }else captureSecond(key);
        return true;
    }
    private void beginChord(ControllerChords.Key key){
        captureFirst=key;
        firstReleased=false;
        captureInfo.setText("已记住「"+keyName(key.code())+"」"+(stick(key)
            ?"。请按下要组合的按钮或扳机。":"。请推动摇杆或按另一个按钮。"));
    }
    private static boolean stick(ControllerChords.Key key){
        return key.code()<0&&!ControllerBindings.trigger(key.code());
    }
    private void captureSecond(ControllerChords.Key incoming){
        if(captureFirst==null||incoming.code()==captureFirst.code())return;
        boolean reverse=stick(captureFirst);
        if(reverse&&stick(incoming))return;
        ControllerChords.Key first=reverse?incoming:captureFirst;
        ControllerChords.Key key=reverse?captureFirst:incoming;
        boolean split=!key.sameDevice(first);
        if(split&&(key.code()>0||first.descriptor().isEmpty()||key.descriptor().isEmpty())){
            captureInfo.setText("已识别「"+keyName(first.code())+"」和「"+keyName(key.code())+"」，但无法匹配设备。请检查手柄模式后重试。");
            return;
        }
        ControllerBindings.Chord chord=new ControllerBindings.Chord(first.code(),key.code());
        String device=split?ControllerBindings.pairScope(first.descriptor(),key.descriptor()):key.descriptor();
        ControllerBindings.Action action=capture,previous=split?bindings.pairedChord(device,chord,true):bindings.resolveChord(device,chord,true);
        boolean earlyRelease=!reverse&&firstReleased&&first.code()>0&&stick(key);
        saveBinding(device,chord.preferenceSuffix(),keyName(first.code())+" + "+keyName(key.code()),previous,()->{
            if(!ControllerBindings.vrShortcut(action))bindings.removeTimeline(device,chord);
            bindings.put(device,chord,action);
            String scope=ControllerBindings.vrShortcut(action)?ControllerBindings.timelineDevice(device):device;
            String flag="early:"+scope+":"+chord.preferenceSuffix();
            if(earlyRelease)remotePrefs.edit().putString(flag,first.descriptor()+":"+first.code()).apply();
            else remotePrefs.edit().remove(flag).apply();
        });
        chords.suppressCaptured(first,key);
    }
    private void assign(String device,int raw){
        if(captureDouble&&!StickDoubleTap.supported(raw)){
            captureInfo.setText("请使用非系统保留的手柄按键或摇杆。");
            return;
        }
        int code=captureDouble?StickDoubleTap.virtual(raw):raw;
        if(captureDialog==null||capture==null)return;
        ControllerBindings.Action action=capture,previous=bindings.resolve(device,code,true);
        saveBinding(device,Integer.toString(code),keyName(code),previous,()->{
            if(!ControllerBindings.vrShortcut(action))bindings.removeTimeline(device,code);
            bindings.put(device,code,action);
        });
    }
    private void saveBinding(String device,String key,String name,ControllerBindings.Action previous,Runnable install){
        ControllerBindings.Action action=capture;
        boolean timeline=ControllerBindings.vrShortcut(action);
        String baseKey=device+":"+key,timelineKey=ControllerBindings.timelineDevice(device)+":"+key;
        Runnable save=()->{
            install.run();
            SharedPreferences.Editor editor=preferences.edit();
            if(!timeline)editor.remove(timelineKey);
            editor.putString(timeline?timelineKey:baseKey,action.name()).apply();
            loadMappings();
            refreshPanel();
            Toast.makeText(activity,"已绑定 "+name+" → "+action.label,Toast.LENGTH_SHORT).show();
        };
        // Keep the learned axes latched until they return to neutral after the dialog closes.
        AlertDialog dialog=captureDialog;clearCapture();dialog.dismiss();
        if(timeline&&previous!=null&&previous!=action){
            new AlertDialog.Builder(activity).setTitle("更改 VR 按键")
                .setMessage("「"+name+"」在 VR 中已绑定「"+previous.label+"」。改为「"+action.label+"」？")
                .setPositiveButton("更改",(d,w)->save.run()).setNegativeButton("取消",null).show();
        }else save.run();
    }
    private void clearCapture(){captureDouble=false;capture=null;captureDialog=null;captureFirst=null;captureInfo=null;}
    private static String keyName(int code){
        if(code < -900 && StickDoubleTap.supported(StickDoubleTap.virtual(code)))
            return "双击 "+keyName(StickDoubleTap.virtual(code));
        if(code==KeyEvent.KEYCODE_BUTTON_THUMBL)return "L3";
        if(code==KeyEvent.KEYCODE_BUTTON_THUMBR)return "R3";
        switch(code){
            case -1:return "左摇杆左";case -2:return "左摇杆右";
            case -3:return "左摇杆上";case -4:return "左摇杆下";
            case -5:return "左扳机";case -6:return "右扳机";
            case -7:return "右摇杆左";case -8:return "右摇杆右";case -9:return "右摇杆上";case -10:return "右摇杆下";
            case -11:return "方向帽左";case -12:return "方向帽右";case -13:return "方向帽上";case -14:return "方向帽下";
            case KeyEvent.KEYCODE_BUTTON_SELECT:return "Select／View";
            case KeyEvent.KEYCODE_DPAD_CENTER:return "方向中键";
            case KeyEvent.KEYCODE_DPAD_LEFT:return "方向左键";case KeyEvent.KEYCODE_DPAD_RIGHT:return "方向右键";
            case KeyEvent.KEYCODE_DPAD_UP:return "方向上键";case KeyEvent.KEYCODE_DPAD_DOWN:return "方向下键";
            case KeyEvent.KEYCODE_ENTER:return "Enter";case KeyEvent.KEYCODE_BUTTON_A:return "手柄 A 键";
            default:return KeyEvent.keyCodeToString(code);
        }
    }
    void showSaved(){
        StringBuilder text=new StringBuilder("VR 转向默认按住方向中键、Enter 或手柄 A 键，再按方向键或推动摇杆、方向帽。\n方向左／右快退或快进 10 秒，上／下拉近或拉远，中键／A／媒体键播放暂停，X 切换投影，Y 回正，Start 恢复初始视角，B 显隐控制栏。VR 影院或原生 VR 中，按 Select／View 或单独长按方向中键后松开可显隐进度条。\n\n自定义映射\n");
        for(Map.Entry<String,?> entry:preferences.getAll().entrySet()){
            int split=entry.getKey().lastIndexOf(':');if(split<0)continue;
            String key=entry.getKey().substring(split+1);
            ControllerBindings.Chord chord=ControllerBindings.Chord.parse(key);
            try{
                String name=chord==null?keyName(Integer.parseInt(key)):keyName(chord.first())+" + "+keyName(chord.second());
                ControllerBindings.Action action=ControllerBindings.parse(String.valueOf(entry.getValue()));
                String device=ControllerBindings.displayDevice(entry.getKey().substring(0,split));
                if(action!=null)text.append(device.isEmpty()?"通用":"设备 "+device.substring(0,Math.min(12,device.length())))
                    .append(" · ").append(name).append(" → ").append(action.label).append('\n');
            }catch(NumberFormatException ignored){}
        }
        TextView info=new TextView(activity);info.setText(text);info.setPadding(32,16,32,16);
        ScrollView scroll=new ScrollView(activity);scroll.addView(info);
        new AlertDialog.Builder(activity).setTitle("按键映射").setView(scroll).setPositiveButton("关闭",null).show();
    }
    void release(){
        if(panel!=null)panel.close();
        active(false);if(inputs!=null)inputs.unregisterInputDeviceListener(deviceListener);
        handler.removeCallbacksAndMessages(null);if(captureDialog!=null)captureDialog.dismiss();session.release();
    }
}
