package net.lumen.media;

/** A temporary rate and its scheduled writes belong to a single gesture and decoder. */
final class HoldSpeed {
    enum Outcome { APPLIED, INTERRUPTED, SUBMITTED, FAILED }

    interface Decoder {
        float rate();
        boolean rate(float next, boolean restoring);
        default void starting(float target, boolean restoring) {}
        default void finished(boolean restoring, Outcome outcome) {}
    }

    interface Scheduler {
        /** Schedule a callback and return its cancellation. */
        Runnable after(Runnable task, int delayMs);
    }

    private static final int STEPS = 3;
    private static final int STEP_MS = 40;
    // LibVLC's native rate readback can trail the write, particularly on a busy device.
    private static final int VERIFY_MS = 120;
    private final Scheduler scheduler;
    private Decoder decoder;
    private Runnable cancelNext;
    private long generation;
    private float original, applied;
    private boolean held, transitioning, restoring;

    HoldSpeed(Scheduler scheduler) {
        this.scheduler = scheduler;
    }

    boolean active() { return held; }
    boolean ownsDecoder() { return decoder != null; }

    boolean begin(Decoder target) {
        if (!end()) return false;
        float baseline;
        try {
            baseline = target.rate();
        } catch (IllegalStateException ignored) {
            return false;
        }
        if (!Float.isFinite(baseline) || baseline <= 0) return false;
        decoder = target;
        original = applied = baseline;
        held = true;
        if (baseline < 2f) startRamp(2f, false);
        return held;
    }

    /** Ordinary finger-up reverses from the last rate actually issued, even mid-ramp. */
    void release() {
        if (!held) return;
        interruptStart();
        held = false;
        if (applied == original) decoder = null;
        else startRamp(original, true);
    }

    /** Interruptions restore synchronously before the owner pauses, replaces or releases the decoder. */
    boolean end() {
        if (decoder == null) return true;
        interruptStart();
        held = false;
        if (applied == original && !transitioning) {
            decoder = null;
            return true;
        }
        if (!transitioning) startObservation(original, true);
        return restoreNow();
    }

    private void interruptStart() {
        invalidate();
        if (transitioning && !restoring) finish(Outcome.INTERRUPTED);
    }

    private void startObservation(float target, boolean restore) {
        transitioning = true;
        restoring = restore;
        decoder.starting(target, restore);
    }

    private void startRamp(float target, boolean restore) {
        startObservation(target, restore);
        step(applied, target, 1);
    }

    private void step(float from, float target, int number) {
        float rate = number == STEPS ? target
            : (float) (from * Math.pow((double) target / from, (double) number / STEPS));
        if (!write(rate)) {
            if (restoring && number < STEPS) restoreNow();
            else fail();
            return;
        }
        if (number < STEPS) later(() -> step(from, target, number + 1), STEP_MS);
        else if (matches(target)) finish(Outcome.APPLIED);
        else later(() -> {
            if (matches(target)) finish(Outcome.APPLIED);
            else fail();
        }, VERIFY_MS);
    }

    private boolean write(float rate) {
        try {
            if (!decoder.rate(rate, restoring)) return false;
            applied = rate;
            return true;
        } catch (IllegalStateException ignored) {
            return false;
        }
    }

    private boolean matches(float target) {
        try {
            return Math.abs(decoder.rate() - target) <= .01f * Math.max(1f, target);
        } catch (IllegalStateException ignored) {
            return false;
        }
    }

    private boolean restoreNow() {
        invalidate();
        if (applied == original && matches(original)) {
            finish(Outcome.APPLIED);
            return true;
        }
        if (!write(original)) {
            finish(Outcome.FAILED);
            return false;
        }
        // The owner may release this decoder immediately. Do not queue a verification against it.
        finish(matches(original) ? Outcome.APPLIED : Outcome.SUBMITTED);
        return true;
    }

    private void fail() {
        boolean failedStart = !restoring;
        held = false;
        finish(Outcome.FAILED);
        if (failedStart) end();
    }

    private void finish(Outcome outcome) {
        Decoder owner = decoder;
        transitioning = false;
        if (restoring) decoder = null;
        owner.finished(restoring, outcome);
    }

    private void invalidate() {
        generation++;
        if (cancelNext != null) {
            cancelNext.run();
            cancelNext = null;
        }
    }

    private void later(Runnable operation, int delayMs) {
        Decoder owner = decoder;
        long ticket = generation;
        cancelNext = scheduler.after(() -> {
            if (decoder != owner || generation != ticket) return;
            cancelNext = null;
            operation.run();
        }, delayMs);
    }
}
