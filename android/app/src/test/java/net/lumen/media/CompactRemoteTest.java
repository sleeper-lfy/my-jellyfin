package net.lumen.media;

import android.os.Handler;
import android.os.Looper;
import android.view.KeyEvent;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;
import static net.lumen.media.CompactRemote.Input.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
public class CompactRemoteTest {
    private static void waitFor(long ms){shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(ms));}
    private static void tap(CompactRemote remote,int code){
        assertTrue(remote.handle(new KeyEvent(KeyEvent.ACTION_DOWN,code)));
        assertTrue(remote.handle(new KeyEvent(KeyEvent.ACTION_UP,code)));
    }
    @Test public void gesturesAreExclusiveAndCancelledOnFocusLoss(){
        var prefs=RuntimeEnvironment.getApplication().getSharedPreferences("compact_test",0);
        int a=KeyEvent.KEYCODE_BUTTON_A,b=KeyEvent.KEYCODE_BUTTON_B;
        prefs.edit().putInt("mode",1).putInt("button0",a).apply();
        var events=new ArrayList<CompactRemote.Input>();
        var remote=new CompactRemote(new Handler(Looper.getMainLooper()),prefs,events::add);
        tap(remote,a);waitFor(300);tap(remote,a);waitFor(100);tap(remote,a);waitFor(300);
        remote.handle(new KeyEvent(KeyEvent.ACTION_DOWN,a));waitFor(1300);
        remote.handle(new KeyEvent(KeyEvent.ACTION_UP,a));tap(remote,a);remote.reset();waitFor(300);
        assertEquals(List.of(PRIMARY,DOUBLE,LONG),events);
        prefs.edit().putInt("mode",2).putInt("button1",b).apply();
        events.clear();tap(remote,a);tap(remote,b);waitFor(300);tap(remote,b);tap(remote,b);waitFor(300);
        assertEquals(List.of(PRIMARY,SECONDARY,MARK),events);
        prefs.edit().clear().apply();
        assertFalse(remote.handle(new KeyEvent(KeyEvent.ACTION_DOWN,a)));
    }
}
