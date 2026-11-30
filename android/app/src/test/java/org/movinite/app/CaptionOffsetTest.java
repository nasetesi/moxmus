package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import org.junit.Test;

public class CaptionOffsetTest {
    private static final String VTT = "WEBVTT\n\n"
        + "1\n00:00:12.225 --> 00:00:15.000\nThe worst part of having a mental illness\n\n"
        + "2\n00:03:42.474 --> 00:03:51.933\nDownload more movies for free from YTS.LT\n\n"
        + "3\n00:26:32.000 --> 00:26:36.000\nA later line\n";

    @Test public void midTitleStreamShiftsCuesByStreamClockBase() {
        // Mid-title resume at 22:50 (start seg 685, 2 s segments)
        String out = CaptionOffset.shiftVtt(VTT, 1_370_000L);
        assertFalse(out.contains("mental illness"));          // ended at 15 s, before 22:50
        assertTrue(out.contains("A later line"));
        assertTrue(out.contains("00:03:42.000"));            // 26:32 - 22:50
        assertTrue(out.contains("00:03:46.000"));
        // The YTS ad at 3:42 is also before 22:50, so it must not appear at the start of the stream
        assertFalse(out.contains("YTS"));
    }

    @Test public void zeroOffsetIsNoop() {
        assertEquals(VTT, CaptionOffset.shiftVtt(VTT, 0));
    }

    @Test public void straddlingCueIsClippedToZero() {
        String vtt = "WEBVTT\n\n00:22:49.000 --> 00:22:52.000\nClipped line\n";
        String out = CaptionOffset.shiftVtt(vtt, 1_370_000L);
        assertTrue(out.contains("Clipped line"));
        assertTrue(out.contains("00:00:00.000"));
        assertTrue(out.contains("00:00:02.000"));
    }

    @Test public void parseAndFormatRoundTrip() {
        assertEquals(222_474L, CaptionOffset.parseTs("00:03:42.474"));
        assertEquals("00:03:42.474", CaptionOffset.formatTs(222_474L));
        assertEquals(1_370_000L, CaptionOffset.parseTs("00:22:50.000"));
    }

    @Test public void isVttLooksAtPath() {
        assertTrue(VttClockDataSource.isVttPath("/api/items/1480/subs/e0.vtt"));
        assertFalse(VttClockDataSource.isVttPath("/api/items/1480/hls/1080p/index.m3u8"));
        assertFalse(VttClockDataSource.isVttPath(null));
    }
}
