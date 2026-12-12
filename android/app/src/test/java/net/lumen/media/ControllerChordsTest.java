package net.lumen.media;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Looper;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowAlertDialog;
import static net.lumen.media.ControllerBindings.Action.*;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
public class ControllerChordsTest {
    private static final int CENTER=KeyEvent.KEYCODE_DPAD_CENTER, LEFT=KeyEvent.KEYCODE_DPAD_LEFT,
        RIGHT=KeyEvent.KEYCODE_DPAD_RIGHT, UP=KeyEvent.KEYCODE_DPAD_UP, DOWN=KeyEvent.KEYCODE_DPAD_DOWN;
    private static final int REMOTE=12, OTHER_REMOTE=13;

    private static final class Host implements PlayerController.Host {
        final List<ControllerBindings.Action> actions=new ArrayList<>();
        boolean vr=true;
        @Override public void action(ControllerBindings.Action action){actions.add(action);}
        @Override public void seek(long position){}
        @Override public boolean vrActive(){return vr;}
    }

    private static KeyEvent event(int device,int action,int key,int repeats){
        long now=SystemClock.uptimeMillis();
        return new KeyEvent(now,now,action,key,repeats,0,device,0,0,InputDevice.SOURCE_KEYBOARD);
    }
    private static KeyEvent down(int key){return event(REMOTE,KeyEvent.ACTION_DOWN,key,0);}
    private static KeyEvent up(int key){return event(REMOTE,KeyEvent.ACTION_UP,key,0);}
    private static void waitMs(long ms){shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ms));}

    @Test public void vrChordRepeatsUntilEitherKeyIsReleasedWithoutRunningSingleActions(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Host host=new Host();PlayerController controller=new PlayerController(lifecycle.get(),host);
            try{
                controller.active(true);
                assertTrue(controller.key(down(CENTER)));
                waitMs(800);
                assertTrue(host.actions.isEmpty());
                assertTrue(controller.key(down(LEFT),key->{fail("The chord must run before keyboard shortcuts");return false;}));
                assertTrue(controller.key(event(REMOTE,KeyEvent.ACTION_DOWN,LEFT,1)));
                assertEquals(List.of(PAN_LEFT),host.actions);
                waitMs(310);
                assertEquals(List.of(PAN_LEFT,PAN_LEFT,PAN_LEFT),host.actions);
                assertTrue(controller.key(up(LEFT)));
                waitMs(500);
                assertEquals(3,host.actions.size());
                controller.key(down(UP));
                assertEquals(PAN_UP,host.actions.get(3));
                assertTrue(controller.key(up(CENTER)));
                waitMs(500);
                assertEquals(4,host.actions.size());
                assertTrue(controller.key(event(REMOTE,KeyEvent.ACTION_DOWN,UP,1)));
                assertTrue(controller.key(up(UP)));
                assertEquals(4,host.actions.size());
            }finally{controller.release();}
        }
    }

    @Test public void separateRemotesAndOrdinaryPlaybackKeepTheirSingleKeyActions(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Host host=new Host();PlayerController controller=new PlayerController(lifecycle.get(),host);
            try{
                controller.active(true);
                controller.key(down(CENTER));
                controller.key(event(OTHER_REMOTE,KeyEvent.ACTION_DOWN,RIGHT,0));
                assertEquals(List.of(FORWARD),host.actions);
                controller.key(up(CENTER));
                assertEquals(List.of(FORWARD,TOGGLE),host.actions);
                controller.key(down(CENTER));controller.key(down(DOWN));
                assertEquals(PAN_DOWN,host.actions.get(2));
                controller.clearHeld();waitMs(800);
                controller.key(up(CENTER));controller.key(up(DOWN));
                assertEquals(3,host.actions.size());
                host.vr=false;
                controller.key(down(CENTER));controller.key(down(LEFT));
                assertEquals(List.of(FORWARD,TOGGLE,PAN_DOWN,TOGGLE,BACKWARD),host.actions);
            }finally{controller.release();}
        }
    }

    @Test public void selectAndSolitaryLongCenterToggleOnceInVr(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Host host=new Host();
            PlayerController controller=new PlayerController(lifecycle.get(),host);
            try{
                controller.active(true);
                int select=KeyEvent.KEYCODE_BUTTON_SELECT;
                int longPress=android.view.ViewConfiguration.getLongPressTimeout();
                controller.key(down(select));
                controller.key(event(REMOTE,KeyEvent.ACTION_DOWN,select,1));
                controller.key(up(select));
                assertEquals(List.of(VR_TIMELINE),host.actions);

                controller.key(down(CENTER));waitMs(longPress-1);controller.key(up(CENTER));
                controller.key(down(CENTER));waitMs(longPress);
                controller.key(event(REMOTE,KeyEvent.ACTION_DOWN,CENTER,1));
                assertEquals(List.of(VR_TIMELINE,TOGGLE),host.actions);
                controller.key(up(CENTER));
                assertEquals(List.of(VR_TIMELINE,TOGGLE,VR_TIMELINE),host.actions);

                controller.key(down(CENTER));waitMs(longPress);controller.key(down(RIGHT));
                controller.key(up(RIGHT));controller.key(up(CENTER));
                assertEquals(List.of(VR_TIMELINE,TOGGLE,VR_TIMELINE,PAN_RIGHT),host.actions);
                controller.key(down(CENTER));waitMs(longPress);controller.clearHeld();
                controller.key(up(CENTER));assertEquals(4,host.actions.size());
                host.vr=false;
                assertFalse(controller.key(down(select)));
                controller.key(down(CENTER));waitMs(longPress);controller.key(up(CENTER));
                assertEquals(TOGGLE,host.actions.get(4));
            }finally{controller.release();}
        }
    }

    @Test public void rebindingAnOccupiedButtonConfirmsTheVrChangeAndPersistsBothMappings()throws Exception{
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();int button=KeyEvent.KEYCODE_BUTTON_B;
            android.content.SharedPreferences prefs=activity.getSharedPreferences("controller_bindings",0);
            String originalKey=":"+button,timelineKey=ControllerBindings.timelineDevice("")+originalKey;
            prefs.edit().clear().putString(originalKey,NEXT_EPISODE.name()).apply();
            Method capture=PlayerController.class.getDeclaredMethod("capture",ControllerBindings.Action.class,boolean.class);
            capture.setAccessible(true);
            PlayerController learning=new PlayerController(activity,host);
            try{
                learning.active(true);
                capture.invoke(learning,VR_TIMELINE,false);
                ShadowAlertDialog.getLatestAlertDialog().dispatchKeyEvent(down(button));
                AlertDialog confirm=ShadowAlertDialog.getLatestAlertDialog();
                assertFalse(prefs.contains(timelineKey));
                confirm.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
                shadowOf(Looper.getMainLooper()).idle();
                assertFalse(prefs.contains(timelineKey));
                capture.invoke(learning,VR_TIMELINE,false);
                ShadowAlertDialog.getLatestAlertDialog().dispatchKeyEvent(down(button));
                confirm=ShadowAlertDialog.getLatestAlertDialog();
                confirm.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
                shadowOf(Looper.getMainLooper()).idle();
                assertEquals(VR_TIMELINE.name(),prefs.getString(timelineKey,null));
                assertEquals(NEXT_EPISODE.name(),prefs.getString(originalKey,null));
            }finally{learning.release();}
            PlayerController restored=new PlayerController(activity,host);
            try{
                restored.active(true);
                restored.key(down(button));restored.key(up(button));
                host.vr=false;
                restored.key(down(button));restored.key(up(button));
                assertEquals(List.of(VR_TIMELINE,NEXT_EPISODE),host.actions);
            }finally{restored.release();prefs.edit().clear().apply();}
        }
    }
    @Test public void customCombinationIsLearnedInOrderAndRestoredAlongsideSingleMappings()throws Exception{
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();host.vr=false;
            int first=KeyEvent.KEYCODE_BUTTON_L1,second=KeyEvent.KEYCODE_BUTTON_X;
            android.content.SharedPreferences prefs=activity.getSharedPreferences("controller_bindings",0);
            prefs.edit().clear().putString(":"+first,"RECENTER").apply();
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                Method capture=PlayerController.class.getDeclaredMethod("capture",ControllerBindings.Action.class,boolean.class);
                capture.setAccessible(true);capture.invoke(controller,NEXT_EPISODE,true);
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                dialog.dispatchKeyEvent(down(first));
                dialog.dispatchKeyEvent(event(OTHER_REMOTE,KeyEvent.ACTION_DOWN,second,0));
                String key=":"+first+"+"+second;
                assertFalse(prefs.contains(key));
                dialog.dispatchKeyEvent(down(second));
                assertEquals("NEXT_EPISODE",prefs.getString(key,null));
                controller.key(event(REMOTE,KeyEvent.ACTION_DOWN,second,1));
                controller.key(up(first));controller.key(up(second));
                assertTrue(host.actions.isEmpty());
            }finally{controller.release();}

            PlayerController restored=new PlayerController(activity,host);
            try{
                restored.active(true);
                restored.key(down(first));restored.key(up(first));
                restored.key(down(first));restored.key(down(second));waitMs(1000);
                restored.key(up(second));restored.key(up(first));
                assertEquals(List.of(RECENTER,NEXT_EPISODE),host.actions);
            }finally{restored.release();prefs.edit().clear().apply();}
        }
    }

    private static MotionEvent motion(int device,int axis,float value){
        return motion(device,axis,value,0);
    }
    private static MotionEvent motion(int device,int axis,float value,float trigger){
        MotionEvent.PointerProperties pointer=new MotionEvent.PointerProperties();
        pointer.id=0;
        MotionEvent.PointerCoords coordinates=new MotionEvent.PointerCoords();
        coordinates.setAxisValue(axis,value);
        coordinates.setAxisValue(MotionEvent.AXIS_LTRIGGER,trigger);
        long now=SystemClock.uptimeMillis();
        return MotionEvent.obtain(now,now,MotionEvent.ACTION_MOVE,1,
            new MotionEvent.PointerProperties[]{pointer},new MotionEvent.PointerCoords[]{coordinates},
            0,0,1,1,device,0,InputDevice.SOURCE_JOYSTICK,0);
    }

    @Test public void learnButtonAndStickInTheDialogAndUseAfterRestart()throws Exception{
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();
            int button=KeyEvent.KEYCODE_BUTTON_A,axis=MotionEvent.AXIS_X;
            android.content.SharedPreferences prefs=activity.getSharedPreferences("controller_bindings",0);
            prefs.edit().clear().apply();
            String key=":"+button+"+"+ControllerBindings.STICK_RIGHT;
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                Method capture=PlayerController.class.getDeclaredMethod("capture",ControllerBindings.Action.class,boolean.class);
                capture.setAccessible(true);capture.invoke(controller,PAN_UP,true);
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                dialog.dispatchKeyEvent(down(button));
                dialog.dispatchGenericMotionEvent(motion(OTHER_REMOTE,axis,.9f));
                dialog.dispatchGenericMotionEvent(motion(REMOTE,axis,.2f));
                assertFalse(prefs.contains(key));
                dialog.dispatchGenericMotionEvent(motion(REMOTE,axis,.9f));
                assertEquals("PAN_UP",prefs.getString(key,null));
                controller.motion(motion(REMOTE,axis,.85f));
                controller.key(up(button));
                controller.motion(motion(REMOTE,axis,0));
                waitMs(500);
                assertTrue(host.actions.isEmpty());
            }finally{controller.release();}

            PlayerController restored=new PlayerController(activity,host);
            try{
                restored.active(true);
                restored.key(down(button));restored.motion(motion(REMOTE,axis,.8f));
                restored.motion(motion(REMOTE,axis,.5f));waitMs(310);
                assertEquals(List.of(PAN_UP,PAN_UP,PAN_UP),host.actions);
                restored.motion(motion(REMOTE,axis,.25f));waitMs(800);
                restored.key(up(button));
                assertEquals(3,host.actions.size());
                restored.key(down(button));restored.motion(motion(REMOTE,axis,.8f));
                restored.key(up(button));waitMs(800);
                restored.motion(motion(REMOTE,axis,0));
                assertEquals(List.of(PAN_UP,PAN_UP,PAN_UP,PAN_UP),host.actions);
                restored.key(down(button));restored.key(up(button));
                restored.motion(motion(REMOTE,axis,.9f));restored.motion(motion(REMOTE,axis,0));
                assertEquals(List.of(PAN_UP,PAN_UP,PAN_UP,PAN_UP,TOGGLE,FORWARD),host.actions);
            }finally{restored.release();prefs.edit().clear().apply();}
        }
    }

    @Test public void defaultVrTurnAcceptsHatAndRightStickAndKeepsRemotesSeparate(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Host host=new Host();PlayerController controller=new PlayerController(lifecycle.get(),host);
            try{
                controller.active(true);controller.key(down(CENTER));
                controller.motion(motion(OTHER_REMOTE,MotionEvent.AXIS_HAT_X,1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_HAT_X,1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_HAT_X,-1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_HAT_X,0));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_RZ,-1));
                controller.key(up(CENTER));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_RZ,0));
                controller.motion(motion(OTHER_REMOTE,MotionEvent.AXIS_HAT_X,0));
                waitMs(500);
                assertEquals(List.of(FORWARD,PAN_RIGHT,PAN_LEFT,PAN_UP),host.actions);
            }finally{controller.release();}
        }
    }

    @Test public void keyboardRemotePanReachesCinemaViewAndKeepsControlsHidden()throws Exception{
        Intent source=new Intent(Intent.ACTION_VIEW).setDataAndType(android.net.Uri.parse("https://example.invalid/video.mp4"),"video/mp4");
        try(ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class,source).create()){
            PlayerActivity activity=lifecycle.get();
            PlayerController controller=(PlayerController)field(activity,"controller");controller.active(true);
            Method mode=PlayerActivity.class.getDeclaredMethod("setVrMode",boolean.class,boolean.class);
            mode.setAccessible(true);mode.invoke(activity,true,true);
            Method controls=PlayerActivity.class.getDeclaredMethod("showControls",boolean.class);
            controls.setAccessible(true);controls.invoke(activity,false);
            VrVideoView view=(VrVideoView)field(activity,"vrVideo");
            activity.dispatchKeyEvent(down(KeyEvent.KEYCODE_ENTER));
            activity.dispatchKeyEvent(down(RIGHT));activity.dispatchKeyEvent(up(RIGHT));
            activity.dispatchKeyEvent(down(DOWN));activity.dispatchKeyEvent(up(DOWN));
            activity.dispatchKeyEvent(up(KeyEvent.KEYCODE_ENTER));
            assertEquals(3,view.getViewYaw(),.001);
            assertEquals(-3,view.getViewPitch(),.001);
            assertFalse(((VrCinemaOverlay.Frame)field(view,"cinemaFrame")).visible());
            assertEquals(false,field(activity,"controlsVisible"));
        }
    }

    private static Object field(Object target,String name)throws Exception{
        Field field=target.getClass().getDeclaredField(name);field.setAccessible(true);return field.get(target);
    }

    @Test public void triggerAndAlternateRightStickLearnAndRelease()throws Exception{
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();
            var prefs=activity.getSharedPreferences("controller_bindings",0);
            prefs.edit().clear().apply();
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                Method capture=PlayerController.class.getDeclaredMethod("capture",ControllerBindings.Action.class,boolean.class);
                capture.setAccessible(true);capture.invoke(controller,PAN_DOWN,true);
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                dialog.dispatchGenericMotionEvent(motion(REMOTE,MotionEvent.AXIS_RX,0,1));
                dialog.dispatchGenericMotionEvent(motion(REMOTE,MotionEvent.AXIS_RX,1,1));
                assertEquals("PAN_DOWN",prefs.getString(":-5+-8",null));
            }finally{controller.release();}
            controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                controller.motion(motion(REMOTE,MotionEvent.AXIS_RX,0,1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_RX,1,1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_RX,1,0));
                waitMs(700);
                controller.motion(motion(REMOTE,MotionEvent.AXIS_RX,0,0));
                assertEquals(List.of(PAN_DOWN),host.actions);
            }finally{controller.release();prefs.edit().clear().apply();}
        }
    }

    @Test public void splitHidOnlyMatchesExplicitlyLearnedEndpoints()throws Exception{
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();
            var prefs=activity.getSharedPreferences("controller_bindings",0);
            prefs.edit().clear().apply();
            var first=new ControllerChords.Key(1,"buttons",KeyEvent.KEYCODE_BUTTON_X);
            var second=new ControllerChords.Key(2,"stick",ControllerBindings.STICK_LEFT);
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                Method capture=PlayerController.class.getDeclaredMethod("capture",ControllerBindings.Action.class,boolean.class);
                capture.setAccessible(true);capture.invoke(controller,PAN_RIGHT,true);
                Method begin=PlayerController.class.getDeclaredMethod("beginChord",ControllerChords.Key.class);
                Method end=PlayerController.class.getDeclaredMethod("captureSecond",ControllerChords.Key.class);
                begin.setAccessible(true);end.setAccessible(true);
                begin.invoke(controller,first);end.invoke(controller,second);
            }finally{controller.release();}
            controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                Field field=PlayerController.class.getDeclaredField("chords");field.setAccessible(true);
                ControllerChords chords=(ControllerChords)field.get(controller);
                assertTrue(chords.key(first,down(first.code()),true,e->fail()));
                assertFalse(chords.direction(new ControllerChords.Key(3,"other",second.code()),true,true));
                assertTrue(chords.direction(second,true,true));
                chords.key(first,up(first.code()),true,e->fail());
                waitMs(600);
                assertEquals(List.of(PAN_RIGHT),host.actions);
            }finally{controller.release();prefs.edit().clear().apply();}
        }
    }

    @Test public void mappingPanelStaysOnSamePageAcrossCapturesAndCancel() throws Exception {
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();
            Host host=new Host();
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                controller.settings();
                AlertDialog panel=ShadowAlertDialog.getLatestAlertDialog();
                Object editor=field(controller,"panel");
                android.widget.Button[] tabs=(android.widget.Button[])field(editor,"tabs");
                android.widget.ScrollView page=((android.widget.ScrollView[])field(editor,"pages"))[1];
                tabs[1].performClick();
                java.util.Map<?,?> rows=(java.util.Map<?,?>)field(editor,"rows");
                android.widget.TextView label=(android.widget.TextView)rows.get(PAN_LEFT);
                android.view.ViewGroup line=(android.view.ViewGroup)label.getParent();
                int a=KeyEvent.KEYCODE_BUTTON_L1,b=KeyEvent.KEYCODE_BUTTON_X;
                line.getChildAt(2).performClick();
                AlertDialog capture=ShadowAlertDialog.getLatestAlertDialog();
                capture.dispatchKeyEvent(down(a));
                capture.dispatchKeyEvent(down(b));
                waitMs(10);
                assertTrue(panel.isShowing());
                assertTrue(label.getText().toString().contains(" + "));
                assertEquals(android.view.View.VISIBLE,page.getVisibility());
                android.widget.TextView other=(android.widget.TextView)rows.get(PAN_RIGHT);
                android.view.ViewGroup right=(android.view.ViewGroup)other.getParent();
                right.getChildAt(1).performClick();
                ShadowAlertDialog.getLatestAlertDialog().dispatchKeyEvent(down(KeyEvent.KEYCODE_BUTTON_R1));
                waitMs(10);
                assertFalse(other.getText().toString().contains("未自定义"));
                right.getChildAt(2).performClick();
                ShadowAlertDialog.getLatestAlertDialog().cancel();
                waitMs(10);
                assertSame(editor,field(controller,"panel"));
                assertTrue(panel.isShowing());
                label.performClick();
                AlertDialog remove=ShadowAlertDialog.getLatestAlertDialog();
                remove.getListView().performItemClick(null,0,0);
                waitMs(10);
                assertTrue(label.getText().toString().contains("未自定义"));
                assertFalse(other.getText().toString().contains("未自定义"));
                assertTrue(host.actions.isEmpty());
                panel.dismiss();
                waitMs(10);
                assertNull(field(controller,"panel"));
            }finally{controller.release();}
        }
    }

    @Test public void captureKeepsReleasedButtonAndPlaybackAcceptsEarlyUp(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();
            int a=KeyEvent.KEYCODE_BUTTON_A;
            var prefs=activity.getSharedPreferences("controller_bindings",0);
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                controller.capture(PAN_UP,true);
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                dialog.dispatchKeyEvent(down(a));
                dialog.dispatchKeyEvent(up(a));
                waitMs(700);
                dialog.dispatchGenericMotionEvent(motion(REMOTE,MotionEvent.AXIS_X,1));
                assertEquals("PAN_UP",prefs.getString(":"+a+"+-2",null));
            }finally{controller.release();}
            controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                controller.key(down(a));controller.key(up(a));
                waitMs(40);
                controller.motion(motion(REMOTE,MotionEvent.AXIS_X,1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_X,0));
                waitMs(400);
                assertEquals(List.of(PAN_UP),host.actions);
                controller.key(down(a));controller.key(up(a));waitMs(200);
                assertEquals(List.of(PAN_UP,TOGGLE),host.actions);
            }finally{controller.release();}
        }
    }

    @Test public void stickFirstSurvivesNeutralAndStoresButtonFirst(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();
            int a=KeyEvent.KEYCODE_BUTTON_L1;
            var prefs=activity.getSharedPreferences("controller_bindings",0);
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                controller.capture(PAN_UP,true);
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                dialog.dispatchGenericMotionEvent(motion(REMOTE,MotionEvent.AXIS_X,-1));
                dialog.dispatchGenericMotionEvent(motion(REMOTE,MotionEvent.AXIS_X,0));
                dialog.dispatchKeyEvent(down(a));
                assertEquals("PAN_UP",prefs.getString(":"+a+"+-1",null));
                assertTrue(host.actions.isEmpty());
            }finally{controller.release();}
        }
    }

    @Test public void compactButtonWithStickDoesNotFirePresetClickOrHold(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();
            int a=KeyEvent.KEYCODE_BUTTON_A;
            activity.getSharedPreferences("vr_remote",0).edit().putInt("mode",2).putInt("button0",a).apply();
            activity.getSharedPreferences("controller_bindings",0).edit().putString(":"+a+"+-2","VR_MARK").apply();
            List<CompactRemote.Input> clicks=new ArrayList<>();
            List<ControllerBindings.Action> actions=new ArrayList<>();
            PlayerController controller=new PlayerController(activity,new PlayerController.Host(){
                public void action(ControllerBindings.Action a){actions.add(a);}
                public void seek(long position){}
                public boolean vrActive(){return true;}
                public void compact(CompactRemote.Input input){clicks.add(input);}
            });
            try{
                controller.active(true);
                controller.key(down(a));controller.motion(motion(REMOTE,MotionEvent.AXIS_X,1));
                waitMs(1500);
                controller.motion(motion(REMOTE,MotionEvent.AXIS_X,0));controller.key(up(a));
                assertEquals(List.of(VR_MARK),actions);
                assertTrue(clicks.isEmpty());
                controller.key(down(a));controller.key(up(a));
                assertEquals(List.of(CompactRemote.Input.PRIMARY),clicks);
            }finally{controller.release();}
        }
    }

    @Test public void directionAndBothStickButtonsSupportSeparateDoubleTaps(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();Host host=new Host();
            PlayerController controller=new PlayerController(activity,host);
            int x=MotionEvent.AXIS_X;
            try{
                controller.active(true);
                controller.captureDouble(NEXT_EPISODE);
                ShadowAlertDialog.getLatestAlertDialog().dispatchGenericMotionEvent(motion(REMOTE,x,1));
                for(int code:new int[]{KeyEvent.KEYCODE_BUTTON_THUMBL,KeyEvent.KEYCODE_BUTTON_THUMBR}){
                    controller.captureDouble(PAUSE);
                    ShadowAlertDialog.getLatestAlertDialog().dispatchKeyEvent(down(code));
                }
            }finally{controller.release();}
            controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                for(int i=0;i<2;i++){
                    controller.motion(motion(REMOTE,x,1));controller.motion(motion(REMOTE,x,0));waitMs(70);
                }
                waitMs(400);
                assertEquals(List.of(NEXT_EPISODE),host.actions);
                controller.motion(motion(REMOTE,x,1));controller.motion(motion(REMOTE,x,0));waitMs(350);
                assertEquals(List.of(NEXT_EPISODE,FORWARD),host.actions);
                for(int code:new int[]{KeyEvent.KEYCODE_BUTTON_THUMBL,KeyEvent.KEYCODE_BUTTON_THUMBR}){
                    controller.key(down(code));controller.key(up(code));waitMs(100);
                    controller.key(down(code));controller.key(up(code));waitMs(350);
                }
                assertEquals(List.of(NEXT_EPISODE,FORWARD,PAUSE,PAUSE),host.actions);
                controller.motion(motion(REMOTE,x,1));controller.motion(motion(REMOTE,x,.9f));
                waitMs(350);controller.motion(motion(REMOTE,x,0));
                assertEquals(FORWARD,host.actions.get(4));
                controller.motion(motion(REMOTE,x,1));controller.clearHeld();waitMs(350);
                assertEquals(5,host.actions.size());
            }finally{controller.release();}
        }
    }

    @Test public void doubleTapPhysicalButtonsAndTriggerOnlyRunOnce(){
        try(ActivityController<Activity> lifecycle=Robolectric.buildActivity(Activity.class).setup()){
            Activity activity=lifecycle.get();
            Host host=new Host();
            PlayerController controller=new PlayerController(activity,host);
            try{
                controller.active(true);
                for(int code:new int[]{KeyEvent.KEYCODE_BUTTON_A,KeyEvent.KEYCODE_BUTTON_B,
                        KeyEvent.KEYCODE_BUTTON_L1,KeyEvent.KEYCODE_DPAD_RIGHT,KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE}){
                    host.actions.clear();
                    controller.captureDouble(NEXT_EPISODE);
                    ShadowAlertDialog.getLatestAlertDialog().dispatchKeyEvent(down(code));
                    for(int i=0;i<2;i++){
                        controller.key(down(code));controller.key(up(code));waitMs(70);
                    }
                    waitMs(350);
                    assertEquals(List.of(NEXT_EPISODE),host.actions);
                }
                host.actions.clear();
                controller.captureDouble(PAUSE);
                ShadowAlertDialog.getLatestAlertDialog().dispatchGenericMotionEvent(motion(REMOTE,MotionEvent.AXIS_X,0,1));
                controller.motion(motion(REMOTE,MotionEvent.AXIS_X,0,0));
                for(int i=0;i<2;i++){
                    controller.motion(motion(REMOTE,MotionEvent.AXIS_X,0,1));
                    controller.motion(motion(REMOTE,MotionEvent.AXIS_X,0,0));
                    waitMs(70);
                }
                waitMs(350);
                assertEquals(List.of(PAUSE),host.actions);
            }finally{controller.release();}
        }
    }
}
