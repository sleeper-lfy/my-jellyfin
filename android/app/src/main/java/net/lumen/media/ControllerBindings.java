package net.lumen.media;

import java.util.HashMap;
import java.util.Map;

/** Stable action IDs and per-device HID / global media-key mappings. */
public final class ControllerBindings {
    public enum Action {
        TOGGLE("播放 / 暂停",false), PLAY("播放",false), PAUSE("暂停",false),
        FORWARD("快进 10 秒",true), BACKWARD("回退 10 秒",true),
        NEXT_EPISODE("下个视频 / 下一集",false), PREVIOUS_EPISODE("上个视频 / 上一集",false),
        PROJECTION("标准 / 鱼眼切换",false), ZOOM_IN("拉近",true), ZOOM_OUT("拉远",true),
        RECENTER("回正朝向",false), RESET_VIEW("恢复初始视角与缩放",false), CONTROLS("显示 / 隐藏控制栏",false),
        VR_BOOKMARKS("VR 书签面板",false), VR_MARK("VR 保存当前书签",false),
        VR_TIMELINE("显示 / 隐藏 VR 进度条",false),
        PAN_LEFT("VR 视角左转",-3,0), PAN_RIGHT("VR 视角右转",3,0),
        PAN_UP("VR 视角上转",0,3), PAN_DOWN("VR 视角下转",0,-3),
        VR_PANEL("VR 快捷菜单",false), VR_SPEED("VR 切换倍速",false),
        NONE("不执行操作",false);
        public final String label;
        public final boolean repeatable;
        final int yawStep,pitchStep;
        Action(String label,boolean repeatable){this(label,repeatable,0,0);}
        Action(String label,int yawStep,int pitchStep){this(label,true,yawStep,pitchStep);}
        Action(String label,boolean repeatable,int yawStep,int pitchStep){this.label=label;this.repeatable=repeatable;this.yawStep=yawStep;this.pitchStep=pitchStep;}
        boolean pans(){return yawStep!=0||pitchStep!=0;}
        int repeatMs(){return pans()?70:250;}
    }
    record Chord(int first,int second){
        static Chord parse(String value){
            int separator=value.indexOf('+');
            if(separator<0)return null;
            try{
                int first=Integer.parseInt(value.substring(0,separator)),second=Integer.parseInt(value.substring(separator+1));
                return (first>0||trigger(first))&&second!=0&&second>=HAT_DOWN&&first!=second?new Chord(first,second):null;
            }catch(NumberFormatException ignored){return null;}
        }
        String preferenceSuffix(){return first+"+"+second;}
    }
    // Key codes follow android.view.KeyEvent; negative codes represent joystick directions/triggers.
    public static final int STICK_LEFT=-1,STICK_RIGHT=-2,STICK_UP=-3,STICK_DOWN=-4,TRIGGER_LEFT=-5,TRIGGER_RIGHT=-6,RIGHT_LEFT=-7,RIGHT_RIGHT=-8,RIGHT_UP=-9,RIGHT_DOWN=-10;
    public static final int HAT_LEFT=-11,HAT_RIGHT=-12,HAT_UP=-13,HAT_DOWN=-14;
    private static int legacyAxis(int code){
        // Previously the direction hat and the left stick shared their single-input bindings.
        return switch(code){
            case HAT_LEFT->STICK_LEFT;case HAT_RIGHT->STICK_RIGHT;
            case HAT_UP->STICK_UP;case HAT_DOWN->STICK_DOWN;
            default->code;
        };
    }
    // Android device descriptors are hashes. Namespace the VR-only override so the normal
    // playback command on the same physical key survives learning a timeline command.
    static boolean vrShortcut(Action action){
        return action==Action.VR_SPEED||action==Action.VR_PANEL||action==Action.VR_TIMELINE||action==Action.VR_BOOKMARKS||action==Action.VR_MARK;
    }
    private static final String TIMELINE_SCOPE="vr-timeline/";
    static String timelineDevice(String device){
        return device.startsWith(TIMELINE_SCOPE)?device:TIMELINE_SCOPE+device;
    }
    static String displayDevice(String storedDevice){
        return storedDevice.startsWith(TIMELINE_SCOPE)?storedDevice.substring(TIMELINE_SCOPE.length()):storedDevice;
    }
    private final Map<Integer,Action> defaults=new HashMap<>();
    private final Map<String,Map<Integer,Action>> overrides=new HashMap<>();
    private final Map<String,Map<Chord,Action>> chords=new HashMap<>();
    public ControllerBindings(){
        bind(Action.TOGGLE,23,66,62,79,85,96); // DPAD center, enter, space, headset hook, play/pause, A
        bind(Action.PLAY,126);bind(Action.PAUSE,127,86);
        bind(Action.FORWARD,22,90,103,STICK_RIGHT,RIGHT_RIGHT);bind(Action.BACKWARD,21,89,102,STICK_LEFT,RIGHT_LEFT);
        bind(Action.NEXT_EPISODE,87);bind(Action.PREVIOUS_EPISODE,88);
        bind(Action.ZOOM_IN,19,105,STICK_UP,RIGHT_UP,TRIGGER_RIGHT);bind(Action.ZOOM_OUT,20,104,STICK_DOWN,RIGHT_DOWN,TRIGGER_LEFT);
        bind(Action.VR_TIMELINE,109); // Android BUTTON_SELECT (Select / View).
        bind(Action.PROJECTION,99);bind(Action.RECENTER,100);bind(Action.CONTROLS,97);bind(Action.RESET_VIEW,108);
    }
    private void bind(Action action,int... keys){for(int key:keys)defaults.put(key,action);}
    public void put(String device,int key,Action action){
        String scope=vrShortcut(action)?timelineDevice(device):device;
        overrides.computeIfAbsent(scope,k->new HashMap<>()).put(key,action);
    }
    void removeTimeline(String device,int key){
        Map<Integer,Action> scoped=overrides.get(timelineDevice(device));
        if(scoped!=null)scoped.remove(key);
    }
    Action custom(String device,int key,boolean vr){
        Map<Integer,Action> own=overrides.get(device),global=overrides.get("");
        Action shortcut=vr?vrMapping(overrides,device,key):null;
        if(shortcut!=null)return shortcut;
        Action action=singleMapping(own,key);
        if(usable(action,vr))return action;
        shortcut=vr?vrMapping(overrides,"",key):null;
        if(shortcut!=null)return shortcut;
        action=singleMapping(global,key);
        return usable(action,vr)?action:null;
    }
    private static <K> Action vrMapping(Map<String,Map<K,Action>> maps,String device,K key){
        Map<K,Action> scoped=maps.get(timelineDevice(device));
        return scoped==null?null:scoped.get(key);
    }
    private static Action singleMapping(Map<Integer,Action> mappings,int code){
        if(mappings==null)return null;
        Action action=mappings.get(code);
        return action!=null?action:mappings.get(legacyAxis(code));
    }
    public Action resolve(String device,int key){return resolve(device,key,true);}
    Action resolve(String device,int key,boolean vr){
        Action action=custom(device,key,vr);
        if(action!=null)return action;
        Action fallback=defaults.get(legacyAxis(key));
        return usable(fallback,vr)?fallback:null;
    }
    private static boolean usable(Action action,boolean vr){
        return action!=null&&(vr||(!action.pans()&&!vrShortcut(action)));
    }
    void put(String device,Chord chord,Action action){
        String scope=vrShortcut(action)?timelineDevice(device):device;
        chords.computeIfAbsent(scope,k->new HashMap<>()).put(chord,action);
    }
    void removeTimeline(String device,Chord chord){
        Map<Chord,Action> scoped=chords.get(timelineDevice(device));
        if(scoped!=null)scoped.remove(chord);
    }
    static boolean trigger(int key){return key==TRIGGER_LEFT||key==TRIGGER_RIGHT;}
    // Android can expose one physical remote as separate keyboard and joystick endpoints.
    static String pairScope(String button,String stick){return button+"/axis/"+stick;}
    Action pairedChord(String scope,Chord chord,boolean vr){
        Action shortcut=vr?vrMapping(chords,scope,chord):null;
        if(shortcut!=null)return shortcut;
        Map<Chord,Action> own=chords.get(scope);
        Action action=own==null?null:own.get(chord);
        return usable(action,vr)?action:null;
    }
    boolean isChordPrefix(String device,int key,boolean vr){
        if(!device.isEmpty()){
            String prefix=pairScope(device,"");
            for(var entry:chords.entrySet()){
                String scope=entry.getKey();
                if((scope.startsWith(prefix)||(vr&&scope.startsWith(timelineDevice(prefix))))
                    &&hasPrefix(entry.getValue(),key,vr))return true;
            }
        }
        return (vr&&(defaultVrPrefix(key)||hasPrefix(chords.get(timelineDevice(device)),key,true)
            ||hasPrefix(chords.get(timelineDevice("")),key,true)))
            ||hasPrefix(chords.get(device),key,vr)||hasPrefix(chords.get(""),key,vr);
    }
    private static boolean hasPrefix(Map<Chord,Action> bindings,int key,boolean vr){
        if(bindings!=null)for(Map.Entry<Chord,Action> binding:bindings.entrySet())
            if(binding.getKey().first==key&&usable(binding.getValue(),vr))return true;
        return false;
    }
    Action resolveChord(String device,Chord chord,boolean vr){
        Map<Chord,Action> own=chords.get(device),global=chords.get("");
        Action shortcut=vr?vrMapping(chords,device,chord):null;
        if(shortcut!=null)return shortcut;
        Action action=own==null?null:own.get(chord);
        if(usable(action,vr))return action;
        shortcut=vr?vrMapping(chords,"",chord):null;
        if(shortcut!=null)return shortcut;
        if(global!=null&&usable(global.get(chord),vr))return global.get(chord);
        if(!vr||!defaultVrPrefix(chord.first))return null;
        return switch(chord.second){
            case 21,STICK_LEFT,RIGHT_LEFT,HAT_LEFT->Action.PAN_LEFT;
            case 22,STICK_RIGHT,RIGHT_RIGHT,HAT_RIGHT->Action.PAN_RIGHT;
            case 19,STICK_UP,RIGHT_UP,HAT_UP->Action.PAN_UP;
            case 20,STICK_DOWN,RIGHT_DOWN,HAT_DOWN->Action.PAN_DOWN;
            default->null;
        };
    }
    private static boolean defaultVrPrefix(int key){return key==23||key==66||key==96;}
    public void clear(){overrides.clear();chords.clear();}
    public static Action parse(String name){try{return Action.valueOf(name);}catch(IllegalArgumentException|NullPointerException ignored){return null;}}
    /** Dead zone + hysteresis avoid accidental actions and chatter from analog controllers. */
    public static int direction(float value,int previous){
        if(previous<0&&value<-.35f)return -1;
        if(previous>0&&value>.35f)return 1;
        return value<-.65f?-1:value>.65f?1:0;
    }
}
