package org.movinite.app;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import org.junit.Test;
import static org.junit.Assert.*;

/** 2.9.3: PlayerActivity must use CaptionSwitch and must not restart on every Off pick. */
public class CaptionOffWiringTest {
    private static String src(String name) throws Exception {
        Path here = Paths.get("app/src/main/java/org/movinite/app/" + name);
        if (!Files.exists(here)) here = Paths.get("src/main/java/org/movinite/app/" + name);
        return new String(Files.readAllBytes(here), StandardCharsets.UTF_8);
    }

    @Test public void offPathUsesCaptionSwitchAndOnlyRestartsForBurn() throws Exception {
        String t = src("PlayerActivity.java");
        assertTrue(t.contains("CaptionSwitch.decide"));
        assertTrue(t.contains("CaptionSwitch.Action.APPLY_TEXT"));
        assertTrue(t.contains("CaptionSwitch.Action.RESTART"));
        assertTrue("Off of a text track must apply the text renderer without startStream",
            t.contains("applyTextTrack()"));
        // The old path always set startAt and called startStream after every pick, including Off.
        assertFalse("unconditional startStream after setting subKey from the Off row must be gone",
            t.contains("if (!burn && \"direct\".equals(mode)) { startStream(mode, startAt); return; }"));
    }

    @Test public void startStreamStopsTheCurrentItemBeforeReplacingIt() throws Exception {
        String t = src("PlayerActivity.java");
        assertTrue(t.contains("clearMediaItems()"));
        assertTrue(t.contains("player.stop()"));
    }

    @Test public void subMenuSkipsNullTracksAndKeepsPlayFromStartWiring() throws Exception {
        String t = src("PlayerActivity.java");
        assertTrue(t.contains("if (t == null) continue;"));
        assertTrue(t.contains("CaptionSwitch.menuTracks(s, subKey)"));
        assertTrue(t.contains("PlaybackStart.resolveStart(fromStart, startAt,"));
        assertTrue(t.contains("openQualityMenu"));
        assertTrue(t.contains("streamBurned"));
        assertTrue(t.contains("CaptionSwitch.decide(subKey, r.key, mode, pb(), firstTranscode(pb()), streamBurned)"));
    }

    /** 2.9.6: text captions are drawn by the app; nothing is attached to the MediaItem. */
    @Test public void textCaptionsAreLoadedByTheAppNotAttachedToTheStream() throws Exception {
        String t = src("PlayerActivity.java");
        assertFalse("no sidecar may be attached to the MediaItem", t.contains("setSubtitleConfigurations"));
        assertFalse(t.contains("VttClockDataSource"));
        assertTrue("ExoPlayer's text renderer stays off",
            t.contains("setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true)"));
        assertTrue("every caption change goes through the loader", t.contains("syncCaptionSource(false);"));
        assertTrue("a 202 (track still being prepared) is retried", t.contains("if (!v.pending())"));
        assertTrue("cues are looked up in title time, with the user's delay",
            t.contains("cues.textAt(clock.absMs(player.getCurrentPosition()) - timing.delayMs())"));
    }

    @Test public void subtitlesSheetHasNoTimingRows() throws Exception {
        String t = src("PlayerActivity.java");
        assertFalse(t.contains("ROW_DELAY"));
        assertFalse(t.contains("ROW_TIMING"));
        assertFalse(t.contains("Align to the soundtrack"));
        assertFalse("a delay saved by 2.9.2-2.9.5 must not apply with no way to reset it",
            t.contains("Prefs.subDelayMs"));
    }

    /** 2.9.6: the full-screen root must not hold D-pad focus, and keys keep the controls up. */
    @Test public void remoteCanAlwaysReachTheControls() throws Exception {
        String t = src("PlayerActivity.java");
        assertTrue(t.contains("root.setFocusable(false);"));
        assertTrue(t.contains("public boolean dispatchKeyEvent(KeyEvent e)"));
        assertTrue(t.contains("bumpChrome();\n            ensureFocus();"));
    }
}
