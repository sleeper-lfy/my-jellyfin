package net.lumen.media;

import android.app.Activity;
import android.hardware.SensorEvent;
import android.os.Looper;
import android.view.MotionEvent;
import android.view.View;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import org.robolectric.shadows.ShadowChoreographer;
import org.robolectric.shadows.ShadowSensorManager;
import org.robolectric.shadows.ShadowSystemClock;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
@LooperMode(LooperMode.Mode.PAUSED)
public class VrGazePlaybackTest {
    private static final long LENGTH = 120_000;
    private final List<Long> seeks = new ArrayList<>();
    private ActivityController<Activity> host;
    private VrVideoView view;

    @Before public void attachVideo() {
        host = Robolectric.buildActivity(Activity.class).setup();
        view = new VrVideoView(host.get(), new VrVideoView.Listener() {
            public void ready() {}
            public void lost() {}
            public void failed(String reason) { fail(reason); }
            public void tap() {}
            public void zoom(float fov) {}
            public boolean gesture(View v, MotionEvent event) { return false; }
            public void seekFromGaze(long position) { seeks.add(position); }
        });
        // Attach for normal animation callbacks without starting a video decoder.
        view.setVisibility(View.GONE);
        host.get().setContentView(view);
        view.configure(false, true, false, false);
        view.setProjection(false, false);
        view.onResume();
        ShadowChoreographer.setPaused(true);
        ShadowChoreographer.setFrameDelay(Duration.ofMillis(10));
        view.setGazeAllowed(true);
        view.setGazePlayback(0, LENGTH);
    }

    @After public void releaseVideo() {
        view.onPause();
        view.release();
        host.close();
    }

    private static void waitMs(long millis) {
        while (millis > 0) {
            long step = Math.min(10, millis);
            ShadowSystemClock.advanceBy(Duration.ofMillis(step));
            shadowOf(Looper.getMainLooper()).idle();
            millis -= step;
        }
    }

    @Test public void remoteExplicitlyOpensBothVrTimelinesAndOnlyDeliberateDwellSeeks() {
        for (boolean cinema : new boolean[]{false, true}) {
            view.setProjection(false, cinema);
            view.recenter();
            seeks.clear();
            // A freshly opened VR mode has neither head tracking nor a previous pan.
            assertTrue(view.toggleTimeline());
            waitMs(2000);
            assertTrue(seeks.isEmpty());
            assertFalse(view.toggleTimeline());

            view.panBy(47, -27);
            waitMs(2500);
            view.panBy(0, -7);
            waitMs(2000);
            assertTrue(seeks.isEmpty());
            assertTrue(view.toggleTimeline());
            waitMs(1800);
            assertTrue(seeks.isEmpty());
            view.panBy(8, 0);
            waitMs(1499);
            assertTrue(seeks.isEmpty());
            waitMs(1);
            assertEquals(1, seeks.size());
            assertTrue(seeks.get(0) > LENGTH / 2);
            waitMs(2000);
            assertEquals(1, seeks.size());

            view.panBy(-8, 30);
            waitMs(4000);
            view.panBy(0, -30);
            waitMs(1500);
            assertEquals(Long.valueOf(LENGTH / 2), seeks.get(1));
            assertFalse(view.toggleTimeline());
        }
    }

    private void startDwell() {
        assertTrue(view.toggleTimeline());
        view.panBy(8, 0);
        waitMs(700);
    }

    @Test public void closingLosingFocusOrLeavingSeekableVrDropsPendingWork() {
        startDwell();
        assertFalse(view.toggleTimeline());
        waitMs(1800);
        startDwell();
        view.setGazeAllowed(false);
        assertFalse(view.toggleTimeline());
        view.setGazeAllowed(true);
        waitMs(1800);
        startDwell();
        view.setGazePlayback(0, 0);
        assertFalse(view.toggleTimeline());
        view.setGazePlayback(0, LENGTH);
        waitMs(1800);
        startDwell();
        view.onPause();
        assertFalse(view.toggleTimeline());
        view.onResume();
        waitMs(1800);
        startDwell();
        view.setProjection(true, false);
        assertFalse(view.toggleTimeline());
        view.setProjection(false, false, true);
        assertFalse(view.toggleTimeline());
        waitMs(1800);
        view.setProjection(false, false);
        assertTrue(view.toggleTimeline());
        assertTrue(seeks.isEmpty());
    }

    private static SensorEvent pose(double heading, double elevation, long timestamp) {
        double z = Math.toRadians(-heading) / 2, x = Math.toRadians(90 + elevation) / 2;
        SensorEvent event = ShadowSensorManager.createSensorEvent(4);
        event.values[0] = (float)(Math.cos(z) * Math.sin(x));
        event.values[1] = (float)(Math.sin(z) * Math.sin(x));
        event.values[2] = (float)(Math.sin(z) * Math.cos(x));
        event.values[3] = (float)(Math.cos(z) * Math.cos(x));
        event.timestamp = timestamp;
        return event;
    }

    @Test public void timelineCentersOnCombinedRemoteAndTrackedPose() {
        view.configure(false, true, false, true);
        view.setTrackingParameters(1, 0, false);
        view.panBy(64, -8);
        view.onSensorChanged(pose(0, 0, 1));
        view.onSensorChanged(pose(33, 19, 20_000_001));
        assertTrue(view.toggleTimeline());
        waitMs(1600);
        assertTrue(seeks.isEmpty());
        view.onSensorChanged(pose(33, 34, 40_000_001));
        waitMs(2500);
        view.onSensorChanged(pose(33, 19, 60_000_001));
        waitMs(1500);
        assertEquals(1, seeks.size());
        assertEquals(LENGTH / 2, seeks.get(0), 1);
    }
}
