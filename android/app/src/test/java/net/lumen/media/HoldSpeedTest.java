package net.lumen.media;

import java.util.ArrayList;
import java.util.List;
import org.junit.Test;
import static org.junit.Assert.*;

public class HoldSpeedTest {
    static final class Fake implements HoldSpeed.Decoder {
        float value, reported;
        boolean lagging, reject, released;
        int rejectAt;
        final List<Float> writes = new ArrayList<>();
        final List<String> observations = new ArrayList<>();
        Fake(float value) { this.value = reported = value; }
        public float rate() {
            if (released) throw new IllegalStateException("released");
            return lagging ? reported : value;
        }
        public boolean rate(float next, boolean restoring) {
            if (released) throw new IllegalStateException("released");
            writes.add(next);
            if (reject || rejectAt == writes.size()) return false;
            value = next;
            return true;
        }
        public void starting(float target, boolean restoring) {
            observations.add((restoring ? "restore " : "start ") + target);
        }
        public void finished(boolean restoring, HoldSpeed.Outcome outcome) {
            observations.add((restoring ? "restore " : "start ") + outcome);
        }
    }

    private static final class Timer implements HoldSpeed.Scheduler {
        Runnable next;
        int delay;
        public Runnable after(Runnable task, int delayMs) {
            assertNull(next);
            next = task;
            delay = delayMs;
            return () -> { if (next == task) next = null; };
        }
        void advance(int ms) {
            assertNotNull(next);
            assertEquals(ms, delay);
            Runnable task = next;
            next = null;
            task.run();
        }
    }

    @Test public void bothTransitionsUseThreeEqualRatiosAndRestoreTheExactBaseline() {
        for (float selected : new float[]{.75f, 1, 1.25f, 1.5f, 1.75f}) {
            Timer timer = new Timer();
            HoldSpeed hold = new HoldSpeed(timer);
            Fake decoder = new Fake(selected);
            double rise = Math.cbrt(2.0 / selected);
            assertTrue(hold.begin(decoder));
            assertTrue(hold.active());
            assertEquals(selected * rise, decoder.value, .00001);
            timer.advance(40);
            assertEquals(selected * rise * rise, decoder.value, .00001);
            timer.advance(40);
            assertEquals(2, decoder.value, 0);
            hold.release();
            assertFalse(hold.active());
            assertTrue(hold.ownsDecoder());
            assertEquals(2 / rise, decoder.value, .00001);
            timer.advance(40);
            assertEquals(2 / rise / rise, decoder.value, .00001);
            timer.advance(40);
            assertEquals(selected, decoder.value, 0);
            assertFalse(hold.ownsDecoder());
            assertTrue(hold.end());
            assertEquals(6, decoder.writes.size());
            assertEquals(List.of("start 2.0", "start APPLIED", "restore " + selected, "restore APPLIED"),
                decoder.observations);
        }
    }

    @Test public void atOrAboveTargetAndInvalidBaselinesNeverWrite() {
        HoldSpeed hold = new HoldSpeed(new Timer());
        for (float selected : new float[]{2, 3, 0, -1, Float.NaN, Float.POSITIVE_INFINITY}) {
            Fake decoder = new Fake(selected);
            boolean valid = Float.isFinite(selected) && selected >= 2;
            assertEquals(valid, hold.begin(decoder));
            assertEquals(valid, hold.active());
            hold.release();
            assertTrue(hold.end());
            assertTrue(decoder.writes.isEmpty());
        }
    }

    @Test public void staleCallbacksCannotWriteAfterReleaseOrDecoderReplacement() {
        Timer timer = new Timer();
        HoldSpeed hold = new HoldSpeed(timer);
        Fake first = new Fake(1.25f), second = new Fake(1.5f);
        hold.begin(first);
        float reached = first.value;
        Runnable staleStart = timer.next;
        hold.release();
        assertEquals(reached * Math.cbrt(1.25 / reached), first.value, .00001);
        Runnable staleRestore = timer.next;
        assertTrue(hold.begin(second));
        assertEquals(1.25f, first.value, 0);
        staleStart.run();
        staleRestore.run();
        assertEquals(3, first.writes.size());
        assertEquals(1, second.writes.size());
        hold.end();
        assertEquals(1.5f, second.value, 0);
        assertFalse(hold.ownsDecoder());
        assertNull(timer.next);
    }

    @Test public void delayedNativeReadbackAllowsSmallRoundingAndDoesNotDropIntermediateWrites() {
        Timer timer = new Timer();
        HoldSpeed hold = new HoldSpeed(timer);
        Fake decoder = new Fake(1.25f);
        decoder.lagging = true;
        assertTrue(hold.begin(decoder));
        timer.advance(40);
        timer.advance(40);
        assertEquals(List.of("start 2.0"), decoder.observations);
        decoder.reported = 1.998f;
        timer.advance(120);
        assertEquals("start APPLIED", decoder.observations.get(1));
        hold.release();
        timer.advance(40);
        timer.advance(40);
        decoder.reported = 1.25f;
        timer.advance(120);
        assertEquals(6, decoder.writes.size());
        assertFalse(hold.ownsDecoder());
    }

    @Test public void rejectedIntermediateStartRollsBackAndARecoveryFailureReleasesTheDecoder() {
        Timer timer = new Timer();
        HoldSpeed hold = new HoldSpeed(timer);
        Fake decoder = new Fake(1.25f);
        decoder.rejectAt = 2;
        assertTrue(hold.begin(decoder));
        timer.advance(40);
        assertEquals(1.25f, decoder.value, 0);
        assertEquals(List.of("start 2.0", "start FAILED", "restore 1.25", "restore APPLIED"),
            decoder.observations);
        assertFalse(hold.ownsDecoder());
        assertNull(timer.next);
        decoder.rejectAt = 0;
        assertTrue(hold.begin(decoder));
        decoder.reject = true;
        assertFalse(hold.end());
        assertFalse(hold.ownsDecoder());
        assertTrue(hold.end());
        assertNull(timer.next);
    }

    @Test public void releasedDecoderAndSynchronousUnconfirmedRestoreLeaveNoCallbacks() {
        Timer timer = new Timer();
        HoldSpeed hold = new HoldSpeed(timer);
        Fake decoder = new Fake(1.5f);
        decoder.released = true;
        assertFalse(hold.begin(decoder));
        decoder.released = false;
        assertTrue(hold.begin(decoder));
        decoder.released = true;
        assertFalse(hold.end());
        assertFalse(hold.ownsDecoder());
        assertNull(timer.next);

        Fake async = new Fake(1.25f);
        hold.begin(async);
        async.lagging = true;
        async.reported = async.value;
        assertTrue(hold.end());
        assertEquals(1.25f, async.value, 0);
        assertEquals("restore SUBMITTED", async.observations.get(3));
        assertNull(timer.next);
        assertFalse(hold.ownsDecoder());
    }

    @Test public void failedIntermediateRestoreTriesTheOriginalImmediately() {
        Timer timer = new Timer();
        HoldSpeed hold = new HoldSpeed(timer);
        Fake decoder = new Fake(1);
        hold.begin(decoder);
        decoder.rejectAt = 2;
        hold.release();
        assertEquals(1, decoder.value, 0);
        assertEquals(List.of("start 2.0", "start INTERRUPTED", "restore 1.0", "restore APPLIED"),
            decoder.observations);
        assertFalse(hold.ownsDecoder());
        assertNull(timer.next);
    }
}
