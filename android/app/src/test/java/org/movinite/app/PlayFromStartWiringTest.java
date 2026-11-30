package org.movinite.app;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import org.junit.Test;
import static org.junit.Assert.*;

public class PlayFromStartWiringTest {
    private static String src(String name) throws Exception {
        Path here = Paths.get("app/src/main/java/org/movinite/app/" + name);
        if (!Files.exists(here)) here = Paths.get("src/main/java/org/movinite/app/" + name);
        return new String(Files.readAllBytes(here), StandardCharsets.UTF_8);
    }

    @Test public void playerHonorsPlayFromStartAndDoesNotReapplyProgress() throws Exception {
        String t = src("PlayerActivity.java");
        assertTrue(t.contains("EXTRA_FROM_START"));
        assertTrue(t.contains("PlaybackStart.resolveStart(fromStart, startAt,"));
        assertFalse("old startAt<=0 progress override must be gone",
            t.contains("if (startAt <= 0)") && t.contains("if (pos > 30) startAt = pos"));
        assertTrue(t.contains("o.optBoolean(\"from_start\""));
        assertFalse("2.9.6 removed the timing rows", t.contains("alignSidecar"));
        assertTrue(t.contains("CaptionTiming"));
        assertTrue(t.contains("PlaybackStart.playerToken(BuildConfigInfo.VERSION, fromStart)"));
        assertTrue(t.contains("PlaybackStart.hlsStartQuery(startSeg, fromStart)"));
        assertTrue("TV menu rows must request focus after layout", t.contains("sheet.post(f::requestFocus)"));
    }
}
