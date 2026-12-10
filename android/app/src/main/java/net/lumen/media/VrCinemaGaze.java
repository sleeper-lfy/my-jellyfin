package net.lumen.media;

/** Shared dwell timing for the cinema screen and a timeline anchored inside VR180. */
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
    private static final float LOOK_DOWN_DEGREES = -24f;
    private static final float REARM_PITCH_DEGREES = -20f;
    private static final long UNSET = -1;

    record Layout(float halfWidth, float halfHeight, float trackHalfWidth, float trackY, boolean panorama) {
        // The track is ~7 degrees below the viewing direction that revealed the panel.
        static final Layout PANORAMA = new Layout(.73f, 0f, .73f, -.125f, true);

        static Layout forAspect(float aspect) {
            float width = Math.min(.73f, .43f * aspect);
            float height = width / aspect;
            return new Layout(width, height, Math.max(.48f, width), -height - .115f, false);
        }
    }

    private boolean visible, awaitingExit, onTrack, panoramaArmed = true;
    private float anchorYaw, anchorPitch;
    private long edgeSince = UNSET, outsideSince = UNSET, targetSince = UNSET;
    private float targetYaw, fraction = -1, progress;

    boolean visible() { return visible; }
    boolean reticleVisible() { return visible && onTrack; }
    float anchorYaw() { return anchorYaw; }
    float anchorPitch() { return anchorPitch; }
    float fraction() { return fraction; }
    float progress() { return progress; }
    boolean needsTick() { return edgeSince != UNSET || outsideSince != UNSET || targetSince != UNSET; }

    void reset() {
        visible = awaitingExit = onTrack = false;
        panoramaArmed = true;
        anchorYaw = anchorPitch = 0;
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
        boolean panorama = layout.panorama;
        if (panorama && pitch >= REARM_PITCH_DEGREES) panoramaArmed = true;
        // Keep this ray-to-panel mapping in sync with the fragment shader.
        float localYaw = VrProjection.wrap(yaw - anchorYaw);
        float localPitch = pitch - anchorPitch;
        double heading = Math.toRadians(localYaw);
        boolean forward = Math.abs(localYaw) < 90 && Math.abs(localPitch) < 90;
        double x = Math.tan(heading);
        double y = Math.tan(Math.toRadians(localPitch));
        if (!panorama) y /= Math.cos(heading);
        boolean atEdge = forward && Math.abs(x) <= layout.halfWidth + EDGE_TOLERANCE
            && Math.abs(y + layout.halfHeight) <= EDGE_TOLERANCE;

        if (!visible) {
            boolean reveal = panorama ? panoramaArmed && pitch <= LOOK_DOWN_DEGREES : atEdge;
            if (!reveal) edgeSince = UNSET;
            else if (edgeSince == UNSET) edgeSince = now;
            else if (now - edgeSince >= REVEAL_MS) {
                visible = true;
                edgeSince = UNSET;
                if (panorama) {
                    anchorYaw = yaw;
                    // Leave room for the track even when already looking almost straight down.
                    anchorPitch = Math.max(-76f, pitch);
                    panoramaArmed = false;
                    double initialY = Math.tan(Math.toRadians(pitch - anchorPitch));
                    awaitingExit = Math.abs(initialY - layout.trackY) <= TRACK_TOLERANCE;
                }
            }
            return UNSET;
        }

        boolean nearTrack = forward && Math.abs(x) <= layout.trackHalfWidth + EDGE_TOLERANCE;
        double trackDistance = Math.abs(y - layout.trackY);
        onTrack = nearTrack && trackDistance <= TRACK_TOLERANCE;
        boolean nearControls = atEdge || (nearTrack && y >= layout.trackY - EXIT_TOLERANCE
            && y <= -layout.halfHeight + EDGE_TOLERANCE);
        if (nearControls) outsideSince = UNSET;
        else if (outsideSince == UNSET) outsideSince = now;
        else if (now - outsideSince >= HIDE_MS) {
            boolean rearmed = panoramaArmed;
            reset();
            panoramaArmed = rearmed;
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
        if (targetSince == UNSET || Math.abs(VrProjection.wrap(yaw - targetYaw)) > TARGET_TOLERANCE_DEGREES) {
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
