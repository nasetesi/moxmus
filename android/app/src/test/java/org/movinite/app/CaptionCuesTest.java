package org.movinite.app;

import org.junit.Test;
import static org.junit.Assert.*;

/** 2.9.6: the app's own caption reader. */
public class CaptionCuesTest {
    private static final String VTT = "WEBVTT\n\nNOTE made by a test\n\n"
        + "1\n00:00:01.000 --> 00:00:03.500 line:85% align:center\n<i>Hello</i> there\nsecond line\n\n"
        + "00:05.000 --> 00:07.000\n<v Sam>Short stamp &amp; entity\n\n"
        + "01:02:03.250 --> 01:02:05.000\n{\\an8}Late in the title\n";

    @Test public void readsCuesInTitleTime() {
        CaptionCues c = CaptionCues.parse(VTT);
        assertEquals(3, c.size());
        assertEquals("", c.textAt(0));
        assertEquals("", c.textAt(999));
        assertEquals("Hello there\nsecond line", c.textAt(1000));
        assertEquals("Hello there\nsecond line", c.textAt(3499));
        assertEquals("", c.textAt(3500));
        assertEquals("Short stamp & entity", c.textAt(6000));
        assertEquals("Late in the title", c.textAt(3_723_250));
        assertEquals("", c.textAt(9_999_999));
    }

    @Test public void midTitleLookupNeedsNoShift() {
        // A stream that starts an hour in still asks with the title time, so the same cue shows.
        StreamClock clock = new StreamClock();
        clock.startHls(3720, 2);
        CaptionCues c = CaptionCues.parse(VTT);
        assertEquals("Late in the title", c.textAt(clock.absMs(4000)));
    }

    @Test public void delayMovesCaptionsLater() {
        CaptionCues c = CaptionCues.parse(VTT);
        long delay = 500;
        assertEquals("", c.textAt(1200 - delay));
        assertEquals("Hello there\nsecond line", c.textAt(1600 - delay));
    }

    @Test public void overlappingCuesStackAndSrtCommasWork() {
        CaptionCues c = CaptionCues.parse("1\r\n00:00:01,000 --> 00:00:10,000\r\nlong\r\n\r\n"
            + "2\r\n00:00:02,000 --> 00:00:03,000\r\nshort\r\n3\r\n00:00:04,000 --> 00:00:05,000\r\nno blank line before\r\n");
        assertEquals("long", c.textAt(1500));
        assertEquals("long\nshort", c.textAt(2500));
        assertEquals("long", c.textAt(3500));
        assertEquals("long\nno blank line before", c.textAt(4500));
    }

    @Test public void emptyPendingOrBrokenFilesAreEmptyNotACrash() {
        assertTrue(CaptionCues.parse(null).isEmpty());
        assertTrue(CaptionCues.parse("").isEmpty());
        assertTrue(CaptionCues.parse("WEBVTT\n\n").isEmpty());
        assertTrue(CaptionCues.parse("<html>502 Bad Gateway</html>").isEmpty());
        assertTrue(CaptionCues.parse("00:00:05.000 --> 00:00:01.000\nbackwards\n").isEmpty());
        assertEquals("", CaptionCues.parse("WEBVTT\n").textAt(1000));
    }
}
