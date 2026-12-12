package net.lumen.media;

import org.junit.Test;
import static org.junit.Assert.*;

public class VrCinemaGazeTest {
    private static final long DURATION = 2_400_000;
    private final VrCinemaGaze gaze = new VrCinemaGaze();

    // A world-space ray through a known point on the panel, independent of the hit test.
    private long lookAt(double x, double y, long now) {
        double pitch = Math.toRadians(gaze.anchorPitch());
        double up = Math.cos(pitch) * y + Math.sin(pitch);
        double forward = Math.cos(pitch) - Math.sin(pitch) * y;
        float yaw = VrProjection.wrap(gaze.anchorYaw() + (float)Math.toDegrees(Math.atan2(x, forward)));
        float elevation = (float)Math.toDegrees(Math.atan2(up, Math.hypot(x, forward)));
        return gaze.update(yaw, elevation, now, DURATION);
    }

    @Test public void headMovementNeverOpensThePanelAndLookingAwayNeverClosesIt() {
        for (int pitch = 0; pitch >= -80; pitch -= 5) {
            gaze.update(35, pitch, 1000 - pitch * 500, DURATION);
            assertFalse(gaze.visible());
            assertFalse(gaze.reticleVisible());
            assertFalse(gaze.needsTick());
        }
        gaze.open(35, -80);
        lookAt(0, 0, 100);
        lookAt(0, 0, 2000);
        assertTrue(gaze.reticleVisible());
        assertFalse(gaze.needsTick());
        assertEquals(-1, gaze.fraction(), 0);
        gaze.update(-100, 20, 2500, DURATION);
        gaze.update(-100, 20, 25_000, DURATION);
        assertTrue(gaze.visible());
        assertFalse(gaze.reticleVisible());
        assertEquals(35, gaze.anchorYaw(), 0);
        assertEquals(-80, gaze.anchorPitch(), 0);
    }

    @Test public void openingJitterCannotSeekAndAThreeDegreeTurnCanArmTheTimer() {
        gaze.open(0, 0);
        gaze.update(2, 0, 0, DURATION);
        assertEquals(-1, gaze.update(-2, 0, 5000, DURATION));
        assertFalse(gaze.needsTick());
        gaze.update(3, 0, 5100, DURATION);
        assertTrue(gaze.needsTick());
        long target = Math.round((double)gaze.fraction() * DURATION);
        assertTrue(target > DURATION / 2);
        assertEquals(-1, gaze.update(3, 0, 6599, DURATION));
        assertEquals(target, gaze.update(3, 0, 6600, DURATION));
        assertEquals(-1, gaze.update(3, 0, 9000, DURATION));
        assertFalse(gaze.needsTick());
    }

    @Test public void trackIsCenteredAndMapsTheEntireRangeAtAnyViewingAngle() {
        for (float pitch : new float[]{-82, 0, 69, 84}) {
            gaze.open(172, pitch);
            lookAt(0, .2, 0);
            lookAt(0, 0, 100);
            assertEquals(DURATION / 2, lookAt(0, 0, 1600));
            lookAt(0, .2, 1700);
            lookAt(-VrCinemaGaze.TRACK_HALF_WIDTH, 0, 1800);
            assertEquals(0, lookAt(-VrCinemaGaze.TRACK_HALF_WIDTH, 0, 3300));
            lookAt(0, .2, 3400);
            lookAt(VrCinemaGaze.TRACK_HALF_WIDTH, 0, 3500);
            assertEquals(DURATION, lookAt(VrCinemaGaze.TRACK_HALF_WIDTH, 0, 5000));
        }
    }

    @Test public void changingTargetLeavingTheBarOrMovingBehindThePanelCancelsDwell() {
        gaze.open(172, -40);
        lookAt(.2, 0, 100);
        lookAt(.3, 0, 1400);
        assertEquals(0, gaze.progress(), 0);
        assertEquals(-1, lookAt(.304, 0, 2899));
        assertTrue(gaze.progress() > .99);
        lookAt(.30, .09, 2900);
        assertFalse(gaze.needsTick());
        assertFalse(gaze.reticleVisible());
        lookAt(.3, 0, 3200);
        gaze.update(-8, 40, 4500, DURATION);
        assertFalse(gaze.needsTick());
        assertTrue(gaze.visible());
        assertFalse(gaze.reticleVisible());
    }

    @Test public void closingOrLosingASeekableVideoDropsThePendingTargetAndAnchor() {
        gaze.open(45, -20);
        lookAt(.2, 0, 0);
        gaze.close();
        assertEquals(-1, lookAt(.2, 0, 3000));
        assertFalse(gaze.visible());
        assertFalse(gaze.needsTick());
        gaze.open(-15, 33);
        assertFalse(gaze.needsTick());
        assertEquals(-15, gaze.anchorYaw(), 0);
        assertEquals(33, gaze.anchorPitch(), 0);
        lookAt(-.2, 0, 3100);
        assertEquals(-1, gaze.update(-15, 33, 4800, 0));
        assertFalse(gaze.visible());
        assertFalse(gaze.reticleVisible());
    }
}
