package org.movinite.app;

import org.junit.Test;
import static org.junit.Assert.*;

public class PlaybackStartTest {
    @Test public void startSegmentUsesSavedTime() {
        assertEquals(0, PlaybackStart.startSegment(0, 2));
        assertEquals(0, PlaybackStart.startSegment(30, 2));
        assertEquals(232, PlaybackStart.startSegment(464, 2));
        assertEquals(1124, PlaybackStart.startSegment(2248, 2));
        assertEquals(0, PlaybackStart.startSegment(100, 0));
    }

    @Test public void transcodeHlsMustNotSeekOnReady() {
        assertFalse(PlaybackStart.shouldSeekOnReady(true, 2248, 0));
        assertFalse(PlaybackStart.shouldSeekOnReady(true, 2248, 2248));
        assertFalse(PlaybackStart.shouldSeekOnReady(true, 0, 0));
    }

    @Test public void directMaySeekOnReady() {
        assertTrue(PlaybackStart.shouldSeekOnReady(false, 2248, 0));
        assertFalse(PlaybackStart.shouldSeekOnReady(false, 2248, 2248));
        assertFalse(PlaybackStart.shouldSeekOnReady(false, 0, 0));
        assertFalse(PlaybackStart.shouldSeekOnReady(false, 1, 0));
    }

    @Test public void fillIsBlockedWhenCaptionsAreBurnedIn() {
        assertFalse(PlaybackStart.allowFillWhenBurnedIn());
        assertTrue(PlaybackStart.fillWithBurnInMessage().toLowerCase().contains("fit"));
        assertFalse(PlaybackStart.fillWithBurnInMessage().toLowerCase().contains("null"));
    }

    @Test public void captionsClearTheChromeAndInsets() {
        assertEquals(48, PlaybackStart.captionBottomPx(48, 200, false, 16));
        assertEquals(248, PlaybackStart.captionBottomPx(48, 200, true, 16));
        assertEquals(200, PlaybackStart.captionBottomPx(0, 200, true, 16));
        assertEquals(16, PlaybackStart.captionBottomPx(0, 200, false, 16));
        assertEquals(16, PlaybackStart.captionBottomPx(-8, 0, false, 16));
    }

    @Test public void playFromStartIgnoresSavedProgress() {
        assertEquals(0, PlaybackStart.resolveStart(true, 0, 2116), 0.01);
        assertEquals(0, PlaybackStart.resolveStart(true, 2116, 2116), 0.01);
        assertEquals(0, PlaybackStart.resolveStart(true, 0, 0), 0.01);
    }

    @Test public void resumeUsesTheRequestedOrSavedTime() {
        assertEquals(2116, PlaybackStart.resolveStart(false, 2116, 1800), 0.01);
        assertEquals(2116, PlaybackStart.resolveStart(false, 0, 2116), 0.01);
        assertEquals(45, PlaybackStart.resolveStart(false, 45, 2116), 0.01);
    }

    @Test public void plainPlayWithNoProgressStartsAtZero() {
        assertEquals(0, PlaybackStart.resolveStart(false, 0, 0), 0.01);
        assertEquals(0, PlaybackStart.resolveStart(false, 0, 12), 0.01);
        assertEquals(0, PlaybackStart.resolveStart(false, 0, 30), 0.01);
    }

    @Test public void playerTokenAddsFsOnlyForPlayFromStart() {
        assertEquals("native-2.9.5", PlaybackStart.playerToken("2.9.5", false));
        assertEquals("native-2.9.5-fs", PlaybackStart.playerToken("2.9.5", true));
        assertEquals("native--fs", PlaybackStart.playerToken(null, true));
        // Server normalize_player strips dots: native-2.9.5-fs -> native-295fs, a new session.
        assertNotEquals(PlaybackStart.playerToken("2.9.5", false),
            PlaybackStart.playerToken("2.9.5", true));
    }

    @Test public void hlsStartQueryMarksPlayFromStartWithoutChangingResume() {
        assertEquals("&start=2484", PlaybackStart.hlsStartQuery(2484, false));
        assertEquals("&start=0&from_start=1", PlaybackStart.hlsStartQuery(0, true));
        assertEquals("&start=0", PlaybackStart.hlsStartQuery(0, false));
        assertEquals("&start=0&from_start=1", PlaybackStart.hlsStartQuery(-3, true));
    }
}
