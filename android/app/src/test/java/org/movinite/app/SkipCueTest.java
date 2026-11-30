package org.movinite.app;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class SkipCueTest {
    @Test public void firstSkipIsTenSeconds() {
        SkipCue c = new SkipCue();
        assertEquals(-10, c.accumulate(-1, 1_000));
        assertEquals("−" + "10s", SkipCue.label(-10));
        assertEquals("+10s", SkipCue.label(10));
        assertEquals("", SkipCue.label(0));
    }

    @Test public void sameDirectionWithinWindowAccumulates() {
        SkipCue c = new SkipCue();
        assertEquals(10, c.accumulate(1, 0));
        assertEquals(20, c.accumulate(1, 400));
        assertEquals(30, c.accumulate(1, 800));
        assertEquals("+30s", SkipCue.label(c.signedSeconds));
    }

    @Test public void oppositeDirectionOrTimeoutResets() {
        SkipCue c = new SkipCue();
        c.accumulate(1, 0);
        assertEquals(-10, c.accumulate(-1, 200));
        c.accumulate(-1, 300);
        assertEquals(-10, c.accumulate(-1, 300 + SkipCue.WINDOW_MS + 1));
    }

    @Test public void sheetStaysBelowTheTopBar() {
        assertEquals(0, SkipCue.sheetMaxHeight(0, 80, 88));
        assertEquals(352, SkipCue.sheetMaxHeight(720, 80, 288));
        assertEquals(0, SkipCue.sheetMaxHeight(100, 80, 40));
        assertEquals(720, SkipCue.sheetMaxHeight(720, 0, 0));
    }
}
