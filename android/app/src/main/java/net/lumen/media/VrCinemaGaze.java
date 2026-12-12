package net.lumen.media;

/** Hit testing and dwell timing on the timeline plane shared by both VR modes. */
final class VrCinemaGaze {
    static final long DWELL_MS = 1500;
    static final float TRACK_HALF_WIDTH = .73f;
    static final float HUD_ABOVE_TRACK = .09f;
    static final float HUD_BELOW_TRACK = .14f;
    private static final double SIDE_TOLERANCE = .045;
    private static final double TRACK_TOLERANCE = .055;
    private static final double EXIT_TOLERANCE = .08;
    private static final double OPENING_TOLERANCE = Math.tan(Math.toRadians(2.5));
    private static final double TARGET_TOLERANCE_DEGREES = .85;
    private static final long UNSET = -1;

    private boolean visible, onTrack, atOpeningPoint, awaitingExit;
    private float anchorYaw, anchorPitch;
    private double anchorSinPitch, anchorCosPitch;
    private long targetSince = UNSET;
    private double targetAngle;
    private float fraction = -1, progress;

    boolean visible() { return visible; }
    boolean reticleVisible() { return onTrack; }
    float anchorYaw() { return anchorYaw; }
    float anchorPitch() { return anchorPitch; }
    float fraction() { return fraction; }
    float progress() { return progress; }
    boolean needsTick() { return targetSince != UNSET; }

    void open(float yaw, float pitch) {
        visible = onTrack = atOpeningPoint = true;
        awaitingExit = false;
        anchorYaw = yaw;
        anchorPitch = pitch;
        anchorSinPitch = Math.sin(Math.toRadians(pitch));
        anchorCosPitch = Math.cos(Math.toRadians(pitch));
        cancelTarget();
    }

    void close() {
        visible = onTrack = atOpeningPoint = awaitingExit = false;
        cancelTarget();
    }

    void suspendForTouch() {
        onTrack = false;
        awaitingExit = true;
        cancelTarget();
    }

    private void cancelTarget() {
        targetSince = UNSET;
        fraction = -1;
        progress = 0;
    }

    long update(float yaw, float pitch, long now, long duration) {
        if (duration <= 0) close();
        if (!visible) return UNSET;

        // Inverse of the camera's yaw and pitch when the button was pressed.
        // The fragment shader projects each eye's rays onto this same stationary plane.
        double heading = Math.toRadians(yaw - anchorYaw);
        double elevation = Math.toRadians(pitch);
        double cosPitch = Math.cos(elevation), sinPitch = Math.sin(elevation);
        double yawZ = cosPitch * Math.cos(heading);
        double depth = anchorSinPitch * sinPitch + anchorCosPitch * yawZ;
        double x = depth > .0001 ? cosPitch * Math.sin(heading) / depth : Double.POSITIVE_INFINITY;
        double y = depth > .0001 ? (anchorCosPitch * sinPitch - anchorSinPitch * yawZ) / depth : Double.POSITIVE_INFINITY;
        boolean withinWidth = Math.abs(x) <= TRACK_HALF_WIDTH + SIDE_TOLERANCE;
        onTrack = withinWidth && Math.abs(y) <= TRACK_TOLERANCE;
        if (!onTrack) {
            cancelTarget();
            if (!withinWidth || Math.abs(y) > EXIT_TOLERANCE) {
                awaitingExit = false;
                atOpeningPoint = false;
            }
            return UNSET;
        }
        if (awaitingExit || (atOpeningPoint && Math.abs(x) <= OPENING_TOLERANCE)) return UNSET;
        atOpeningPoint = false;

        double angle = Math.toDegrees(Math.atan(x));
        if (targetSince == UNSET || Math.abs(angle - targetAngle) > TARGET_TOLERANCE_DEGREES) {
            targetSince = now;
            targetAngle = angle;
            fraction = (float)Math.max(0, Math.min(1, (x / TRACK_HALF_WIDTH + 1) * .5));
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
