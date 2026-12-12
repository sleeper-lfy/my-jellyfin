package net.lumen.media;

import android.os.Handler;
import android.os.Looper;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.annotation.LooperMode;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadow.api.Shadow;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.interfaces.ILibVLC;
import org.videolan.libvlc.interfaces.IMedia;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,qualifiers="w393dp-h852dp-mdpi",shadows={HoldGestureUiTest.DecoderShadow.class,HoldGestureUiTest.MediaShadow.class},instrumentedPackages="org.videolan.libvlc")
@LooperMode(LooperMode.Mode.PAUSED)
public class HoldGestureUiTest {
    @Implements(value=MediaPlayer.class,isInAndroidSdk=false)
    public static class DecoderShadow {
        float speed=1.25f,rateAtPause=Float.NaN;boolean playing=true,rejectRestore;
        final List<Float> rateWrites=new ArrayList<>();
        MediaPlayer.EventListener listener;
        MediaPlayer.TrackDescription[] subtitleTracks;
        @Implementation protected void __constructor__(ILibVLC ignored){}
        @Implementation protected void setMedia(IMedia media){}
        @Implementation protected void setEventListener(MediaPlayer.EventListener next){listener=next;}
        @Implementation protected boolean isPlaying(){return playing;}
        @Implementation protected boolean isSeekable(){return true;}
        @Implementation protected long getTime(){return 0;}
        @Implementation protected long getLength(){return 0;}
        @Implementation protected IMedia.VideoTrack getCurrentVideoTrack(){return null;}
        @Implementation protected MediaPlayer.TrackDescription[] getSpuTracks(){return subtitleTracks;}
        @Implementation protected boolean setSpuDelay(long delay){return true;}
        @Implementation protected float getRate(){return speed;}
        @Implementation protected void setRate(float next){rateWrites.add(next);if(!rejectRestore||next!=1.25f)speed=next;}
        @Implementation protected void pause(){rateAtPause=speed;playing=false;}
    }
    @Implements(value=Media.class,isInAndroidSdk=false)
    public static class MediaShadow {
        final List<String> options=new ArrayList<>();
        List<String> optionsAtDecoderSetup;
        @Implementation protected void __constructor__(ILibVLC ignored,String path){}
        @Implementation protected void setHWDecoderEnabled(boolean enabled,boolean force){optionsAtDecoderSetup=new ArrayList<>(options);}
        @Implementation protected void addOption(String option){options.add(option);}
    }
    private static final class DecoderEvent extends MediaPlayer.Event {
        DecoderEvent(int type){super(type);}
        DecoderEvent(float buffering){super(Buffering,buffering);}
        DecoderEvent(long position){super(TimeChanged,position);}
        DecoderEvent(int trackType,int trackId){super(ESAdded,trackType,trackId);}
    }
    private Object get(Object target,String name)throws Exception{Field field=target.getClass().getDeclaredField(name);field.setAccessible(true);return field.get(target);}
    private void set(Object target,String name,Object value)throws Exception{Field field=target.getClass().getDeclaredField(name);field.setAccessible(true);field.set(target,value);}
    private FrameLayout build(PlayerActivity activity)throws Exception{
        Method build=PlayerActivity.class.getDeclaredMethod("buildPlayerUi",android.content.SharedPreferences.class);build.setAccessible(true);build.invoke(activity,activity.getSharedPreferences("playback",0));FrameLayout root=(FrameLayout)get(activity,"root");
        for(int pass=0;pass<3;pass++){root.measure(View.MeasureSpec.makeMeasureSpec(393,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(852,View.MeasureSpec.EXACTLY));root.layout(0,0,393,852);}return root;
    }
    private long gesture(View root,int action,long down,float x,float y){long now=android.os.SystemClock.uptimeMillis();MotionEvent event=MotionEvent.obtain(down,now,action,x,y,0);root.dispatchTouchEvent(event);event.recycle();return now;}
    private static void advance(long millis){
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(millis));
    }
    private static float intermediate(float from,float to,int step){
        return (float)(from*Math.pow(to/from,step/3.0));
    }

    private DecoderShadow prepareMp4(PlayerActivity activity) throws Exception {
        return prepareMedia(activity,new Media(null,"sample.mp4"),PlaybackInput.forSource("sample.mp4","video/mp4",true));
    }
    private DecoderShadow prepareMedia(PlayerActivity activity,Media media,PlaybackInput input) throws Exception {
        build(activity);
        MediaPlayer decoder=new MediaPlayer((ILibVLC)null);
        set(activity,"started",true);
        set(activity,"externalPlayback",true);
        set(activity,"player",decoder);
        set(activity,"playbackInput",input);
        Method prepare=PlayerActivity.class.getDeclaredMethod("finishStartPlayback",Media.class,boolean.class);
        prepare.setAccessible(true);
        prepare.invoke(activity,media,true);
        return Shadow.extract(decoder);
    }
    @Test public void mediaCachingIsConfiguredBeforeVlcSelectsTheHardwareDecoder() throws Exception {
        for (PlaybackInput input : PlaybackInput.values()) {
            try (ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()) {
                PlayerActivity activity=lifecycle.get();
                Media media=new Media(null,"sample");
                MediaShadow config=Shadow.extract(media);
                try {
                    prepareMedia(activity,media,input);
                    assertNotNull(config.optionsAtDecoderSetup);
                    if (input==PlaybackInput.STANDARD || input==PlaybackInput.SEAMLESS_FILE) {
                        assertFalse(config.options.stream().anyMatch(option->option.startsWith(":file-caching=")
                            ||option.startsWith(":network-caching=")));
                    } else {
                        assertTrue(input.name(),config.optionsAtDecoderSetup.contains(":file-caching=40"));
                        assertTrue(input.name(),config.optionsAtDecoderSetup.contains(":network-caching=40"));
                    }
                } finally {set(activity,"player",null);}
            }
        }
    }
    private static MediaPlayer.TrackDescription subtitleTrack(int id) throws Exception {
        var constructor=MediaPlayer.TrackDescription.class.getDeclaredConstructor(int.class,String.class);
        constructor.setAccessible(true);
        return constructor.newInstance(id,"Subtitle");
    }
    @Test public void embeddedMp4SubtitleSchedulesOneNativeInputRetry() throws Exception {
        for (boolean reportedByPlaying : new boolean[]{false,true}) {
            try (ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()) {
                PlayerActivity activity=lifecycle.get();
                DecoderShadow engine=prepareMp4(activity);
                try {
                    // Count restart requests without opening a native decoder on the test JVM.
                    class RetryHandler extends Handler {
                        int scheduled;
                        RetryHandler(){super(Looper.getMainLooper());}
                        @Override public boolean sendMessageAtTime(android.os.Message message,long time){scheduled++;return true;}
                    }
                    RetryHandler retries=new RetryHandler();
                    set(activity,"handler",retries);
                    engine.subtitleTracks=new MediaPlayer.TrackDescription[]{subtitleTrack(2)};
                    DecoderEvent subtitle=new DecoderEvent(Media.Track.Type.Text,2);
                    DecoderEvent playing=new DecoderEvent(MediaPlayer.Event.Playing);
                    engine.listener.onEvent(reportedByPlaying?playing:subtitle);
                    assertEquals(PlaybackInput.NATIVE_FILE,get(activity,"inputOverride"));
                    engine.listener.onEvent(subtitle);
                    engine.listener.onEvent(playing);
                    assertEquals(1,retries.scheduled);
                    assertEquals(false,get(activity,"ready"));
                } finally {set(activity,"player",null);}
            }
        }
    }
    @Test public void lateSubtitleTrackDoesNotReopenAnAlreadyPlayingMp4() throws Exception {
        try (ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()) {
            PlayerActivity activity=lifecycle.get();
            DecoderShadow engine=prepareMp4(activity);
            try {
                engine.subtitleTracks=new MediaPlayer.TrackDescription[]{subtitleTrack(-1)};
                engine.listener.onEvent(new DecoderEvent(Media.Track.Type.Text,-1));
                engine.listener.onEvent(new DecoderEvent(Media.Track.Type.Audio,1));
                engine.listener.onEvent(new DecoderEvent(MediaPlayer.Event.Playing));
                assertEquals(true,get(activity,"ready"));
                engine.subtitleTracks=new MediaPlayer.TrackDescription[]{subtitleTrack(3)};
                engine.listener.onEvent(new DecoderEvent(Media.Track.Type.Text,3));
                engine.listener.onEvent(new DecoderEvent(MediaPlayer.Event.Playing));
                assertNull(get(activity,"inputOverride"));
            } finally {set(activity,"player",null);}
        }
    }
    private void noSpeedPopup(View view){
        if(view.getVisibility()!=View.VISIBLE)return;
        if(view instanceof TextView){String text=((TextView)view).getText().toString();assertFalse(text.contains("倍速播放中"));assertFalse(text.contains("松手恢复"));assertFalse("No visible speed text during an active hold",text.contains("×"));}
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++)noSpeedPopup(((ViewGroup)view).getChildAt(i));
    }
    @Test public void rootLongPressWaitsFourHundredMillisThenSpeedsUpWithoutAnyPopup()throws Exception{
        try(ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()){
            PlayerActivity activity=lifecycle.get();FrameLayout root=build(activity);activity.getSharedPreferences("player",0).edit().putFloat("speed",1.25f).apply();MediaPlayer decoder=new MediaPlayer((ILibVLC)null);DecoderShadow engine=Shadow.extract(decoder);set(activity,"player",decoder);
            try{
                View overlay=(View)get(activity,"overlay"),panel=(View)get(activity,"bottomDock");
                long down=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                advance(399);assertTrue(engine.rateWrites.isEmpty());
                advance(1);
                assertEquals(intermediate(1.25f,2f,1),engine.speed,.001f);
                assertTrue(((HoldSpeed)get(activity,"holdSpeed")).active());
                assertEquals(View.INVISIBLE,overlay.getVisibility());assertEquals(View.VISIBLE,panel.getVisibility());
                noSpeedPopup(overlay);assertEquals(1.25f,activity.getSharedPreferences("player",0).getFloat("speed",0),0);
                advance(39);assertEquals(1,engine.rateWrites.size());
                advance(1);assertEquals(intermediate(1.25f,2f,2),engine.speed,.001f);
                advance(40);assertEquals(2f,engine.speed,0);
                gesture(root,MotionEvent.ACTION_UP,down,80,240);
                assertEquals(intermediate(2f,1.25f,1),engine.speed,.001f);
                assertFalse(((HoldSpeed)get(activity,"holdSpeed")).active());
                assertEquals(View.VISIBLE,overlay.getVisibility());assertEquals(View.VISIBLE,panel.getVisibility());
                advance(40);assertEquals(intermediate(2f,1.25f,2),engine.speed,.001f);
                advance(39);assertEquals(5,engine.rateWrites.size());
                advance(1);assertEquals(1.25f,engine.speed,0);assertEquals(6,engine.rateWrites.size());
            }finally{set(activity,"player",null);}
        }
    }
    @Test public void bufferingAndRepeatedPlayingEventsDoNotChangeTheHeldRate()throws Exception{
        try(ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()){
            PlayerActivity activity=lifecycle.get();FrameLayout root=build(activity);
            activity.getSharedPreferences("player",0).edit().putFloat("speed",1.25f).apply();
            MediaPlayer decoder=new MediaPlayer((ILibVLC)null);
            DecoderShadow engine=Shadow.extract(decoder);
            engine.speed=1f;
            set(activity,"player",decoder);
            set(activity,"started",true);
            set(activity,"externalPlayback",true);
            set(activity,"buffering",true);
            try{
                Method prepare=PlayerActivity.class.getDeclaredMethod("finishStartPlayback",Media.class,boolean.class);
                prepare.setAccessible(true);
                prepare.invoke(activity,new Media(null,"sample.mp4"),true);
                assertEquals(List.of(1.25f),engine.rateWrites);
                assertTrue((boolean)get(activity,"externalPlayWhenResumed"));
                engine.listener.onEvent(new DecoderEvent(MediaPlayer.Event.Playing));
                engine.listener.onEvent(new DecoderEvent(1000L));

                long down=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(400));
                engine.listener.onEvent(new DecoderEvent(20f));
                assertEquals(intermediate(1.25f,2f,1),engine.speed,.001f);
                View spinner=root.findViewWithTag("playerBuffering");
                assertEquals(View.VISIBLE,spinner.getVisibility());
                assertEquals(root,spinner.getParent());
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(80));
                engine.listener.onEvent(new DecoderEvent(MediaPlayer.Event.Playing));
                engine.listener.onEvent(new DecoderEvent(1200L));
                assertEquals(View.INVISIBLE,spinner.getVisibility());
                assertTrue(((HoldSpeed)get(activity,"holdSpeed")).active());
                assertEquals(2f,engine.speed,0);

                gesture(root,MotionEvent.ACTION_UP,down,80,240);
                engine.listener.onEvent(new DecoderEvent(20f));
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(120));
                engine.listener.onEvent(new DecoderEvent(MediaPlayer.Event.Playing));
                engine.listener.onEvent(new DecoderEvent(1320L));
                assertEquals(1.25f,engine.speed,0);
                assertEquals(7,engine.rateWrites.size()); // One saved rate, then both three-step transitions.
                PlaybackMeasurements measurements=(PlaybackMeasurements)get(activity,"measurements");
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1500));
                measurements.finishElapsedSpeedChange(android.os.SystemClock.elapsedRealtime());
                assertEquals(80,measurements.holdStart.progressMs);
                assertEquals(80,measurements.holdStart.bufferedMs);
                assertEquals(120,measurements.holdRestore.progressMs);
                assertEquals(120,measurements.holdRestore.bufferedMs);
            }finally{set(activity,"player",null);}
        }
    }
    @Test public void landscapeBackdropWaitsUntilAfterTheReleaseTransition()throws Exception{
        try(ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()){
            PlayerActivity activity=lifecycle.get();FrameLayout root=build(activity);
            root.measure(View.MeasureSpec.makeMeasureSpec(852,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(393,View.MeasureSpec.EXACTLY));
            root.layout(0,0,852,393);
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            MediaPlayer decoder=new MediaPlayer((ILibVLC)null);
            Handler handler=(Handler)get(activity,"handler");
            Runnable sample=(Runnable)get(activity,"sampleBackdrop");
            set(activity,"player",decoder);
            set(activity,"started",true);
            try{
                long down=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),120,160);
                handler.postDelayed(sample,500);
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(400));
                assertTrue(((HoldSpeed)get(activity,"holdSpeed")).active());
                assertFalse(handler.hasCallbacks(sample));

                gesture(root,MotionEvent.ACTION_UP,down,120,160);
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(399));
                assertTrue(handler.hasCallbacks(sample));
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1));
                assertFalse(handler.hasCallbacks(sample));
            }finally{set(activity,"player",null);}
        }
    }
    @Test public void cancellingMovingLosingFocusPausingAndMultitouchRestoreRateAndPriorVisibility()throws Exception{
        for(String ending:new String[]{"cancel","move","focus","pause","multitouch"})try(ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()){
            PlayerActivity activity=lifecycle.get();FrameLayout root=build(activity);boolean visible=!ending.equals("focus");if(!visible)root.findViewWithTag("videoGestures").performClick();MediaPlayer decoder=new MediaPlayer((ILibVLC)null);DecoderShadow engine=Shadow.extract(decoder);set(activity,"player",decoder);
            try{
                long down=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                advance(440);
                assertEquals(ending,intermediate(1.25f,2f,2),engine.speed,.001f);
                noSpeedPopup((View)get(activity,"overlay"));
                switch(ending){
                    case "cancel":gesture(root,MotionEvent.ACTION_CANCEL,down,80,240);break;
                    case "move":gesture(root,MotionEvent.ACTION_MOVE,down,160,240);break;
                    case "focus":activity.onWindowFocusChanged(false);break;
                    case "pause":activity.onPause();break;
                    default:
                        MotionEvent.PointerProperties first=new MotionEvent.PointerProperties(),second=new MotionEvent.PointerProperties();first.id=0;second.id=1;first.toolType=second.toolType=MotionEvent.TOOL_TYPE_FINGER;
                        MotionEvent.PointerCoords a=new MotionEvent.PointerCoords(),b=new MotionEvent.PointerCoords();a.x=80;a.y=240;b.x=120;b.y=250;
                        MotionEvent multiple=MotionEvent.obtain(down,android.os.SystemClock.uptimeMillis(),MotionEvent.ACTION_POINTER_DOWN|(1<<MotionEvent.ACTION_POINTER_INDEX_SHIFT),2,new MotionEvent.PointerProperties[]{first,second},new MotionEvent.PointerCoords[]{a,b},0,0,1,1,0,0,InputDevice.SOURCE_TOUCHSCREEN,0);root.dispatchTouchEvent(multiple);multiple.recycle();
                }
                assertEquals(ending,1.25f,engine.speed,0);assertFalse(((HoldSpeed)get(activity,"holdSpeed")).active());assertEquals(ending,visible,get(activity,"controlsVisible"));
                int writes=engine.rateWrites.size();
                advance(200);assertEquals(ending,writes,engine.rateWrites.size());
            }finally{set(activity,"player",null);}
        }
    }
    @Test public void failureToRestoreStillShowsTheActionablePlaybackWarning()throws Exception{
        try(ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()){
            PlayerActivity activity=lifecycle.get();FrameLayout root=build(activity);MediaPlayer decoder=new MediaPlayer((ILibVLC)null);DecoderShadow engine=Shadow.extract(decoder);set(activity,"player",decoder);
            try{
                long down=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                advance(480);assertEquals(2f,engine.speed,0);
                engine.rejectRestore=true;
                gesture(root,MotionEvent.ACTION_UP,down,80,240);
                advance(250);
                TextView status=(TextView)get(activity,"status");
                assertEquals(View.VISIBLE,status.getVisibility());
                assertTrue(status.getText().toString().contains("恢复原速失败"));
                assertFalse(((HoldSpeed)get(activity,"holdSpeed")).active());
            }
            finally{set(activity,"player",null);}
        }
    }

    @Test public void pressingAgainDuringRestoreAndReleasingDuringAccelerationKeepsTheSelectedRate() throws Exception {
        try (ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()) {
            PlayerActivity activity=lifecycle.get();
            FrameLayout root=build(activity);
            MediaPlayer decoder=new MediaPlayer((ILibVLC)null);
            DecoderShadow engine=Shadow.extract(decoder);
            set(activity,"player",decoder);
            try {
                long first=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                advance(480);
                gesture(root,MotionEvent.ACTION_UP,first,80,240);
                advance(10);
                long second=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                advance(100);
                assertEquals(1.25f,engine.speed,0);
                int restoredWrites=engine.rateWrites.size();
                advance(299);
                assertEquals(restoredWrites,engine.rateWrites.size());
                advance(1);
                float firstStep=engine.speed;
                assertEquals(intermediate(1.25f,2f,1),firstStep,.001f);
                advance(10);
                gesture(root,MotionEvent.ACTION_UP,second,80,240);
                advance(80);
                assertEquals(1.25f,engine.speed,0);
                for (float rate : engine.rateWrites.subList(restoredWrites,engine.rateWrites.size()))
                    assertTrue("A cancelled acceleration step wrote "+rate,rate<=firstStep);
                int finalWrites=engine.rateWrites.size();
                advance(400);
                assertEquals(finalWrites,engine.rateWrites.size());
            } finally {set(activity,"player",null);}
        }
    }

    @Test public void pausingDuringTheReleaseTransitionRestoresRateBeforePausingTheDecoder() throws Exception {
        try (ActivityController<PlayerActivity> lifecycle=Robolectric.buildActivity(PlayerActivity.class).create()) {
            PlayerActivity activity=lifecycle.get();
            FrameLayout root=build(activity);
            MediaPlayer decoder=new MediaPlayer((ILibVLC)null);
            DecoderShadow engine=Shadow.extract(decoder);
            set(activity,"player",decoder);
            try {
                long down=gesture(root,MotionEvent.ACTION_DOWN,android.os.SystemClock.uptimeMillis(),80,240);
                advance(480);
                gesture(root,MotionEvent.ACTION_UP,down,80,240);
                advance(20);
                assertTrue(engine.speed>1.25f);
                activity.onPause();
                assertEquals(1.25f,engine.rateAtPause,0);
                assertEquals(1.25f,engine.speed,0);
                assertFalse(engine.playing);
                int writes=engine.rateWrites.size();
                advance(200);
                assertEquals(writes,engine.rateWrites.size());
            } finally {set(activity,"player",null);}
        }
    }
}
