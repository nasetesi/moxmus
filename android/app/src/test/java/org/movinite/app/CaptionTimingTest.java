package org.movinite.app;

import org.junit.Test;
import static org.junit.Assert.*;

public class CaptionTimingTest {
    @Test public void clampAndBump() {
        CaptionTiming t = new CaptionTiming();
        assertEquals(0, t.delayMs());
        assertEquals(100, t.bump(100));
        assertEquals(1_100, t.bump(1_000));
        t.bump(-2_000);
        assertEquals(-900, t.delayMs());
        t.setDelayMs(99_000);
        assertEquals(CaptionTiming.MAX_MS, t.delayMs());
        t.setDelayMs(-99_000);
        assertEquals(CaptionTiming.MIN_MS, t.delayMs());
    }

    @Test public void shiftMsAddsAPositiveDelayByShiftingLess() {
        CaptionTiming t = new CaptionTiming();
        t.setDelayMs(500);
        // mid-title base 2116 s, plus 0.5 s delay: cues are shifted by 2115.5 s
        assertEquals(2_116_000L - 500, t.shiftMs(2_116_000L));
        t.setDelayMs(-500);
        assertEquals(2_116_000L + 500, t.shiftMs(2_116_000L));
    }

    @Test public void label() {
        assertEquals("0.0 s", CaptionTiming.label(0));
        assertEquals("+1.0 s", CaptionTiming.label(1_000));
        assertEquals("-0.1 s", CaptionTiming.label(-100));
    }
}
