package net.lumen.media;

import org.junit.Test;
import static org.junit.Assert.*;

public class VrCinemaGazeTest {
    private static final long DURATION = 2_400_000;
    private final VrCinemaGaze gaze = new VrCinemaGaze();
    private final VrCinemaGaze.Layout layout = VrCinemaGaze.Layout.forAspect(16f / 9);

    private static float yawAt(double x) { return (float)Math.toDegrees(Math.atan(x)); }
    private static float pitchAt(double x, double y) {
        return (float)Math.toDegrees(Math.atan(y / Math.hypot(x, 1)));
    }

    private long lookAt(double x, double y, long now) {
        return gaze.update(layout, yawAt(x), pitchAt(x, y), now, DURATION);
    }

    private void reveal(long now) {
        lookAt(0, -layout.halfHeight(), now);
        lookAt(0, -layout.halfHeight(), now + VrCinemaGaze.REVEAL_MS);
        assertTrue(gaze.visible());
    }

    @Test public void lowerEdgeRevealsAndLeavingControlsHidesTheTimeline() {
        lookAt(0, 0, 0);
        lookAt(0, 0, 500);
        assertFalse(gaze.visible());
        lookAt(0, -layout.halfHeight(), 600);
        lookAt(0, -layout.halfHeight(), 899);
        assertFalse(gaze.visible());
        lookAt(0, 0, 900);
        reveal(1000);
        lookAt(0, 0, 2100);
        lookAt(0, 0, 4099);
        assertTrue(gaze.visible());
        lookAt(0, 0, 4100);
        assertFalse(gaze.visible());
        assertFalse(gaze.needsTick());
    }

    @Test public void dwellAllowsSmallHeadMovementAndSeeksOnceUntilTheViewerLooksAway() {
        reveal(0);
        double x = layout.trackHalfWidth() * (2 * .6075 - 1);
        assertEquals(-1, lookAt(x, layout.trackY(), 500));
        assertEquals(-1, lookAt(x + .012, layout.trackY(), 1999));
        assertTrue(gaze.progress() > .99);
        assertEquals(1_458_000, lookAt(x + .012, layout.trackY(), 2000));
        assertEquals(-1, lookAt(-.2, layout.trackY(), 3500));
        assertEquals(-1, lookAt(-.2, layout.trackY(), 5000));
        lookAt(0, -layout.halfHeight(), 5500);
        assertEquals(-1, lookAt(0, layout.trackY(), 6000));
        assertEquals(DURATION / 2, lookAt(0, layout.trackY(), 7500));
    }

    @Test public void changingTargetsLeavingTheBarOrLosingTheVideoCancelsTheCountdown() {
        reveal(0);
        lookAt(0, layout.trackY(), 500);
        lookAt(.3, layout.trackY(), 1800);
        assertEquals(0, gaze.progress(), 0);
        assertEquals(-1, lookAt(.3, layout.trackY(), 2000));
        lookAt(0, -layout.halfHeight(), 2200);
        assertEquals(-1, gaze.fraction(), 0);
        lookAt(.3, layout.trackY(), 2700);
        assertEquals(-1, gaze.update(layout, 0, 0, 4200, 0));
        assertFalse(gaze.visible());
        assertFalse(gaze.needsTick());
    }

    @Test public void timelineMapsBothEndsAndPortraitVideoKeepsItsAspect() {
        VrCinemaGaze.Layout portrait = VrCinemaGaze.Layout.forAspect(9f / 16);
        assertEquals(9f / 16, portrait.halfWidth() / portrait.halfHeight(), .00001f);
        assertTrue(portrait.trackY() < -portrait.halfHeight());
        reveal(0);
        lookAt(-layout.trackHalfWidth(), layout.trackY(), 500);
        assertEquals(0, lookAt(-layout.trackHalfWidth(), layout.trackY(), 2000));
        lookAt(0, -layout.halfHeight(), 2300);
        lookAt(layout.trackHalfWidth(), layout.trackY(), 2500);
        assertEquals(DURATION, lookAt(layout.trackHalfWidth(), layout.trackY(), 4000));
    }
}
