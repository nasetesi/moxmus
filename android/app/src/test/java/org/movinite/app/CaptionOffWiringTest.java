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
        assertTrue(t.contains("PlaybackStart.resolveStart(fromStart, startAt,"));
        assertTrue(t.contains("openQualityMenu"));
        assertTrue(t.contains("streamBurned"));
        assertTrue(t.contains("CaptionSwitch.decide(subKey, r.key, mode, pb(), firstTranscode(pb()), streamBurned)"));
    }

    @Test public void offDoesNotAttachVttAndClearsTheOverlay() throws Exception {
        String t = src("PlayerActivity.java");
        assertTrue("textSubs must return no sidecar configs when Off",
            t.contains("if (subKey == null || subKey.isEmpty()) return out;"));
        assertTrue(t.contains("setTrackTypeDisabled(C.TRACK_TYPE_TEXT, off)"));
        assertTrue(t.contains("subtitleView.setCues(java.util.Collections.emptyList())"));
        assertTrue("onCues must not paint when Off",
            t.contains("if (subKey == null || subKey.isEmpty()) subtitleView.setCues"));
    }
}
