package net.lumen.media;

/** World-space geometry and dwell timing for a cinema screen on the z=1 plane. */
final class VrCinemaGaze {
    static final long REVEAL_MS = 300;
    static final long DWELL_MS = 1500;
    static final long HIDE_MS = 2000;
    static final float HUD_ABOVE_TRACK = .09f;
    static final float HUD_BELOW_TRACK = .14f;
    private static final double EDGE_TOLERANCE = .045;
    private static final double TRACK_TOLERANCE = .055;
    private static final double EXIT_TOLERANCE = .08;
    private static final float TARGET_TOLERANCE_DEGREES = .85f;
    private static final long UNSET = -1;

    record Layout(float halfWidth, float halfHeight, float trackHalfWidth, float trackY) {
        static Layout forAspect(float aspect) {
            float width = Math.min(.73f, .43f * aspect);
            float height = width / aspect;
            return new Layout(width, height, Math.max(.48f, width), -height - .115f);
        }
    }

    private boolean visible, awaitingExit;
    private long edgeSince = UNSET, outsideSince = UNSET, targetSince = UNSET;
    private float targetYaw, fraction = -1, progress;

    boolean visible() { return visible; }
    float fraction() { return fraction; }
    float progress() { return progress; }
    boolean needsTick() { return edgeSince != UNSET || outsideSince != UNSET || targetSince != UNSET; }

    void reset() {
        visible = awaitingExit = false;
        edgeSince = outsideSince = UNSET;
        cancelTarget();
    }

    private void cancelTarget() {
        targetSince = UNSET;
        fraction = -1;
        progress = 0;
    }

    long update(Layout layout, float yaw, float pitch, long now, long duration) {
        if (duration <= 0) {
            reset();
            return UNSET;
        }
        // The center ray uses the same pitch and yaw rotations as the video shader.
        double heading = Math.toRadians(yaw);
        boolean forward = Math.abs(yaw) < 90;
        double x = Math.tan(heading);
        double y = Math.tan(Math.toRadians(pitch)) / Math.cos(heading);
        boolean atEdge = forward && Math.abs(x) <= layout.halfWidth + EDGE_TOLERANCE
            && Math.abs(y + layout.halfHeight) <= EDGE_TOLERANCE;

        if (!visible) {
            if (!atEdge) edgeSince = UNSET;
            else if (edgeSince == UNSET) edgeSince = now;
            else if (now - edgeSince >= REVEAL_MS) {
                visible = true;
                edgeSince = UNSET;
            }
            return UNSET;
        }

        boolean nearTrack = forward && Math.abs(x) <= layout.trackHalfWidth + EDGE_TOLERANCE;
        double trackDistance = Math.abs(y - layout.trackY);
        boolean onTrack = nearTrack && trackDistance <= TRACK_TOLERANCE;
        boolean nearControls = atEdge || (nearTrack && y >= layout.trackY - EXIT_TOLERANCE
            && y <= -layout.halfHeight + EDGE_TOLERANCE);
        if (nearControls) outsideSince = UNSET;
        else if (outsideSince == UNSET) outsideSince = now;
        else if (now - outsideSince >= HIDE_MS) {
            reset();
            return UNSET;
        }

        if (awaitingExit) {
            if (!nearTrack || trackDistance > EXIT_TOLERANCE) awaitingExit = false;
            return UNSET;
        }
        if (!onTrack) {
            cancelTarget();
            return UNSET;
        }
        if (targetSince == UNSET || Math.abs(yaw - targetYaw) > TARGET_TOLERANCE_DEGREES) {
            targetSince = now;
            targetYaw = yaw;
            fraction = (float)Math.max(0, Math.min(1, (x / layout.trackHalfWidth + 1) * .5));
        }
        long elapsed = now - targetSince;
        if (elapsed < DWELL_MS) {
            progress = (float)elapsed / DWELL_MS;
            return UNSET;
        }
        long position = Math.round((double)fraction * duration);
        awaitingExit = true;
        cancelTarget();
        return position;
    }
}
