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

    @Test public void reticleAppearsOnlyWhileLookingDirectlyAtTheRevealedTrack() {
        lookAt(0, layout.trackY(), 0);
        assertFalse(gaze.reticleVisible());
        reveal(100);
        assertFalse(gaze.reticleVisible());
        lookAt(0, layout.trackY(), 450);
        assertTrue(gaze.reticleVisible());
        lookAt(0, -layout.halfHeight(), 600);
        assertTrue(gaze.visible());
        assertFalse(gaze.reticleVisible());
        assertEquals(-1, gaze.fraction(), 0);
    }

    private long panorama(float yaw, float pitch, long now) {
        return gaze.update(VrCinemaGaze.Layout.PANORAMA, yaw, pitch, now, DURATION);
    }

    @Test public void vr180TimelineAnchorsWhereRevealedAndMapsHorizontalTurnsAcrossTheYawSeam() {
        panorama(145, -15, 0);
        panorama(145, -15, 400);
        assertFalse(gaze.visible());
        panorama(145, -27, 500);
        panorama(160, -27, 800);
        assertTrue(gaze.visible());
        assertFalse(gaze.reticleVisible());
        assertEquals(160, gaze.anchorYaw(), 0);
        assertEquals(-27, gaze.anchorPitch(), 0);
        float pitch = gaze.anchorPitch() + yawAt(VrCinemaGaze.Layout.PANORAMA.trackY());
        // A still target straddling the +/-180 seam must keep its original dwell time.
        panorama(179.9f, pitch, 850);
        assertTrue(gaze.reticleVisible());
        long target = Math.round((double)gaze.fraction() * DURATION);
        assertTrue(target > DURATION / 2);
        assertEquals(-1, panorama(-179.9f, pitch, 2349));
        assertEquals(target, panorama(-179.9f, pitch, 2350));
        assertEquals(-1, panorama(-176, pitch, 4100));
        assertEquals(160, gaze.anchorYaw(), 0);
        panorama(160, -27, 4200);
        assertFalse(gaze.reticleVisible());
        panorama(160, pitch, 4250);
        assertEquals(DURATION / 2, panorama(160, pitch, 5750));
    }

    @Test public void vr180TimelineClosesOnTurningAwayAndRearmsOnLevelingTheView() {
        panorama(0, -30, 0);
        panorama(0, -30, 300);
        panorama(120, -30, 350);
        panorama(120, -30, 2350);
        assertFalse(gaze.visible());
        panorama(120, -30, 3000);
        panorama(120, -30, 3600);
        assertFalse(gaze.visible());
        panorama(120, 0, 3700);
        panorama(120, -30, 3800);
        panorama(120, -30, 4100);
        assertTrue(gaze.visible());
        assertEquals(120, gaze.anchorYaw(), 0);
        assertEquals(-1, gaze.update(VrCinemaGaze.Layout.PANORAMA, 120, -37, 5000, 0));
        assertFalse(gaze.visible());
        assertFalse(gaze.reticleVisible());
    }
}
