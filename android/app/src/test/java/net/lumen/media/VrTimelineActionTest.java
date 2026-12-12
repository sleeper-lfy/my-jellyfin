package net.lumen.media;

import android.content.Intent;
import android.net.Uri;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.ViewGroup;
import java.lang.reflect.Method;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.util.ReflectionHelpers;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.interfaces.ILibVLC;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,shadows=VrTimelineActionTest.Decoder.class,instrumentedPackages="org.videolan.libvlc")
public class VrTimelineActionTest {
    @Implements(value=MediaPlayer.class,isInAndroidSdk=false)
    public static class Decoder {
        boolean seekable=true;
        long duration=120_000;
        int seeks;
        @Implementation protected void __constructor__(ILibVLC ignored){}
        @Implementation protected boolean isSeekable(){return seekable;}
        @Implementation protected boolean isPlaying(){return true;}
        @Implementation protected long getTime(){return 17_000;}
        @Implementation protected long getLength(){return duration;}
        @Implementation protected long setTime(long value){seeks++;return value;}
    }

    private static void stick(PlayerActivity activity,int axis,float value){
        android.view.MotionEvent.PointerProperties p=new android.view.MotionEvent.PointerProperties();
        android.view.MotionEvent.PointerCoords c=new android.view.MotionEvent.PointerCoords();
        c.setAxisValue(axis,value);
        android.view.MotionEvent e=android.view.MotionEvent.obtain(0,0,2,1,
            new android.view.MotionEvent.PointerProperties[]{p},new android.view.MotionEvent.PointerCoords[]{c},
            0,0,1,1,7,0,InputDevice.SOURCE_JOYSTICK,0);
        try{assertTrue(activity.dispatchGenericMotionEvent(e));}finally{e.recycle();}
    }
    private static void pressSelect(PlayerActivity activity) {press(activity,KeyEvent.KEYCODE_BUTTON_SELECT);}
    private static void press(PlayerActivity activity,int code) {
        long now=SystemClock.uptimeMillis();
        for (int action : new int[]{KeyEvent.ACTION_DOWN,KeyEvent.ACTION_UP}) {
            KeyEvent event=new KeyEvent(now,now,action,code,0,0,7,0,0,InputDevice.SOURCE_GAMEPAD);
            assertTrue(activity.dispatchKeyEvent(event));
        }
    }

    private static VrCinemaOverlay.Frame frame(VrVideoView video) {
        return ReflectionHelpers.getField(video,"cinemaFrame");
    }

    @Test public void selectOpensOnlyASeekableVrTimelineAndFocusLossClosesIt() throws Exception {
        for (boolean cinema : new boolean[]{true,false}) {
            Intent source=new Intent(Intent.ACTION_VIEW).setDataAndType(Uri.parse("https://example.invalid/video.mp4"),"video/mp4");
            try (ActivityController<PlayerActivity> host=Robolectric.buildActivity(PlayerActivity.class,source).create()) {
                PlayerActivity activity=host.get();
                MediaPlayer player=new MediaPlayer((ILibVLC)null);
                Decoder decoder=Shadow.extract(player);
                ReflectionHelpers.setField(activity,"player",player);
                ReflectionHelpers.setField(activity,"playerGlRendering",true);
                VrVideoView video=ReflectionHelpers.getField(activity,"vrVideo");
                // Exercise live window focus and controller dispatch without creating an EGL display.
                ((ViewGroup)video.getParent()).removeView(video);
                try {
                    host.start().resume().visible().windowFocusChanged(true);
                    assertTrue(activity.hasWindowFocus());
                    Method mode=PlayerActivity.class.getDeclaredMethod("setVrMode",boolean.class,boolean.class);
                    mode.setAccessible(true);
                    mode.invoke(activity,true,cinema);
                    assertFalse(frame(video).visible());
                    pressSelect(activity);
                    assertFalse(frame(video).visible());
                    ReflectionHelpers.setField(activity,"ready",true);
                    decoder.seekable=false;
                    pressSelect(activity);
                    assertFalse(frame(video).visible());
                    decoder.seekable=true;
                    decoder.duration=0;
                    pressSelect(activity);
                    assertFalse(frame(video).visible());

                    decoder.duration=120_000;
                    var prefs=activity.getSharedPreferences("vr_remote",0);
                    prefs.edit().putInt("mode",2).putInt("button0",KeyEvent.KEYCODE_BUTTON_A)
                        .putInt("button1",KeyEvent.KEYCODE_BUTTON_B).apply();
                    press(activity,KeyEvent.KEYCODE_BUTTON_B);
                    org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(300));
                    assertTrue(frame(video).visible());
                    assertTrue(frame(video).bookmark().contains("选择进度"));
                    press(activity,KeyEvent.KEYCODE_BUTTON_A);
                    assertTrue(frame(video).visible());
                    assertNull(frame(video).bookmark());
                    press(activity,KeyEvent.KEYCODE_BUTTON_A);
                    assertFalse(frame(video).visible());
                    prefs.edit().clear().apply();
                    pressSelect(activity);
                    assertTrue(frame(video).visible());
                    assertEquals(-1f,frame(video).fraction(),0);
                    assertEquals(0f,frame(video).dwell(),0);
                    assertEquals(17_000,frame(video).position());
                    assertEquals(120_000,frame(video).duration());
                    pressSelect(activity);
                    assertFalse(frame(video).visible());
                    pressSelect(activity);
                    assertTrue(frame(video).visible());
                    host.windowFocusChanged(false);
                    assertFalse(frame(video).visible());
                    pressSelect(activity);
                    assertFalse(frame(video).visible());
                    host.windowFocusChanged(true);
                    assertFalse(frame(video).visible());
                    assertEquals(0,decoder.seeks);
                } finally {
                    ReflectionHelpers.setField(activity,"player",null);
                }
            }
        }
    }

    private static void awaitLabel(VrVideoView video,String label)throws Exception{
        long end=System.currentTimeMillis()+5000;
        do{
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            String text=frame(video).bookmark();
            if(text!=null&&text.contains(label))return;
            Thread.sleep(10);
        }while(System.currentTimeMillis()<end);
        fail("Expected "+label+", got "+frame(video).bookmark());
    }

    @Test public void remoteSavesAndSeeksOnlyAfterConfirmation() throws Exception {
        Intent source=new Intent(Intent.ACTION_VIEW).setDataAndType(Uri.parse("https://example.invalid/video.mp4"),"video/mp4");
        try(okhttp3.mockwebserver.MockWebServer server=new okhttp3.mockwebserver.MockWebServer();
            ActivityController<PlayerActivity> host=Robolectric.buildActivity(PlayerActivity.class,source).create()){
            server.start();
            String marks="{\"items\":[{\"position\":45,\"title\":\"Later\"},{\"position\":5,\"title\":\"First\"}]}";
            for(String body:new String[]{marks,"{}",marks})server.enqueue(new okhttp3.mockwebserver.MockResponse().setBody(body));
            PlayerActivity activity=host.get();
            MediaPlayer player=new MediaPlayer((ILibVLC)null);
            Decoder decoder=Shadow.extract(player);
            ReflectionHelpers.setField(activity,"player",player);
            ReflectionHelpers.setField(activity,"playerGlRendering",true);
            VrVideoView video=ReflectionHelpers.getField(activity,"vrVideo");
            ((ViewGroup)video.getParent()).removeView(video);
            try{
                host.start().resume().visible().windowFocusChanged(true);
                Method mode=PlayerActivity.class.getDeclaredMethod("setVrMode",boolean.class,boolean.class);
                mode.setAccessible(true);
                mode.invoke(activity,true,true);
                ReflectionHelpers.setField(activity,"api",new Api(new Connection(server.url("/").toString(),"abcdefghijklmnopqrstuvwxyz123456")));
                ReflectionHelpers.setField(activity,"file",new org.json.JSONObject().put("id",42));
                ReflectionHelpers.setField(activity,"externalPlayback",false);
                ReflectionHelpers.setField(activity,"ready",true);
                pressSelect(activity);
                press(activity,KeyEvent.KEYCODE_DPAD_DOWN);
                awaitLabel(video,"保存当前时间点");
                press(activity,KeyEvent.KEYCODE_DPAD_CENTER);
                awaitLabel(video,"已保存");
                assertEquals("GET",server.takeRequest().getMethod());
                okhttp3.mockwebserver.RecordedRequest post=server.takeRequest();
                assertEquals("/api/files/42/bookmarks",post.getPath());
                assertEquals(17,new org.json.JSONObject(post.getBody().readUtf8()).getDouble("position"),.001);
                pressSelect(activity);
                pressSelect(activity);
                press(activity,KeyEvent.KEYCODE_DPAD_DOWN);
                awaitLabel(video,"保存当前时间点");
                press(activity,KeyEvent.KEYCODE_DPAD_RIGHT);
                assertTrue(frame(video).bookmark().contains("First"));
                assertFalse(frame(video).reticle());
                assertNotNull(frame(video).wheel());
                stick(activity,android.view.MotionEvent.AXIS_X,-1);
                assertEquals("Later",frame(video).wheel().title());
                stick(activity,android.view.MotionEvent.AXIS_RX,1);
                stick(activity,android.view.MotionEvent.AXIS_RX,0);
                assertEquals("First",frame(video).wheel().title());
                assertEquals(0,decoder.seeks);
                press(activity,KeyEvent.KEYCODE_BUTTON_A);
                assertEquals(1,decoder.seeks);
                assertFalse(frame(video).visible());
            }finally{
                ReflectionHelpers.setField(activity,"player",null);
                ReflectionHelpers.setField(activity,"file",null);
                ReflectionHelpers.setField(activity,"externalPlayback",true);
            }
        }
    }
}
