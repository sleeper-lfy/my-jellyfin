package net.lumen.media;

import android.app.Activity;
import android.os.Looper;
import android.view.MotionEvent;
import android.view.View;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import org.robolectric.shadows.ShadowChoreographer;
import org.robolectric.shadows.ShadowSystemClock;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
@LooperMode(LooperMode.Mode.PAUSED)
public class VrGazePlaybackTest {
    private static final long LENGTH = 120_000;

    private static void waitMs(long millis) {
        while (millis > 0) {
            long step = Math.min(10, millis);
            ShadowSystemClock.advanceBy(Duration.ofMillis(step));
            shadowOf(Looper.getMainLooper()).idle();
            millis -= step;
        }
    }

    private static void aimAtMiddle(VrVideoView view) {
        view.recenter();
        view.panBy(0, -27);
        waitMs(400);
        view.panBy(0, -6);
    }

    @Test public void remoteAloneSeeksOnceAndPendingDwellCancelsOutsideImmersiveSeekablePlayback() {
        List<Long> seeks = new ArrayList<>();
        try (ActivityController<Activity> host = Robolectric.buildActivity(Activity.class).setup()) {
            VrVideoView view = new VrVideoView(host.get(), new VrVideoView.Listener() {
                public void ready() {}
                public void lost() {}
                public void failed(String reason) { fail(reason); }
                public void tap() {}
                public void zoom(float fov) {}
                public boolean gesture(View v, MotionEvent event) { return false; }
                public void seekFromGaze(long position) { seeks.add(position); }
            });
            // Attach for normal animation callbacks. This interaction does not require a video surface.
            view.setVisibility(View.GONE);
            host.get().setContentView(view);
            view.configure(false, true, false, false);
            view.setProjection(false, false);
            view.onResume();
            try {
                // Robolectric normally advances uptime every time a vsync is requested.
                // Deliver only the frames whose real-time deadlines the test has reached.
                ShadowChoreographer.setPaused(true);
                ShadowChoreographer.setFrameDelay(Duration.ofMillis(10));
                view.setGazeAllowed(true);
                view.setGazePlayback(0, LENGTH);
                aimAtMiddle(view);
                waitMs(1499);
                assertTrue(seeks.isEmpty());
                waitMs(1);
                assertEquals(List.of(LENGTH / 2), seeks);
                waitMs(1800);
                assertEquals(1, seeks.size());

                aimAtMiddle(view);
                view.setGazeAllowed(false);
                waitMs(1700);
                view.setGazeAllowed(true);
                aimAtMiddle(view);
                view.setGazePlayback(0, 0);
                waitMs(1700);
                view.setGazePlayback(0, LENGTH);
                aimAtMiddle(view);
                view.onPause();
                waitMs(1700);
                view.onResume();
                aimAtMiddle(view);
                view.setProjection(true, false);
                aimAtMiddle(view);
                waitMs(1700);
                view.setProjection(false, false, true);
                aimAtMiddle(view);
                waitMs(1700);
                assertEquals(List.of(LENGTH / 2), seeks);

                view.setProjection(false, false);
                aimAtMiddle(view);
                waitMs(1600);
                assertEquals(List.of(LENGTH / 2, LENGTH / 2), seeks);
            } finally {
                view.onPause();
                view.release();
            }
        }
    }
}
