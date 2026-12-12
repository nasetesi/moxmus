package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

import org.junit.Test;

/** 2.10.9 (MS-117): a stream that fails on a seek is reopened once, and never at the very end. */
public class SeekRecoveryTest {
    private static final long DUR = 6_032_000L;   // "Pressure"

    @Test public void aFailedSeekReopensAtItsTarget() {
        assertEquals(3600.0, SeekRecovery.reopenAtS(5_672_000L, 3_600_000L, DUR), 0.001);
        assertEquals(5900.0, SeekRecovery.reopenAtS(5_672_000L, 5_900_000L, DUR), 0.001);
    }

    @Test public void aTargetAtTheEndGoesBackToWhereTheViewerWas() {
        assertEquals(5672.0, SeekRecovery.reopenAtS(5_672_000L, DUR - 400L, DUR), 0.001);
        assertEquals(5672.0, SeekRecovery.reopenAtS(5_672_000L, DUR - 30_000L, DUR), 0.001);
        assertEquals(6001.0, SeekRecovery.reopenAtS(5_672_000L, DUR - 31_000L, DUR), 0.001);
    }

    @Test public void anUnknownLengthOrTargetIsSafe() {
        assertEquals(100.0, SeekRecovery.reopenAtS(50_000L, 100_000L, 0L), 0.001);
        assertEquals(50.0, SeekRecovery.reopenAtS(50_000L, -1L, DUR), 0.001);
        assertEquals(0.0, SeekRecovery.reopenAtS(-1L, -1L, DUR), 0.001);
    }

    @Test public void thePlayerRetriesOnceAtTheSameQualityBeforeSteppingDown() throws Exception {
        Path p = Paths.get("app/src/main/java/org/movinite/app/PlayerActivity.java");
        if (!Files.exists(p)) p = Paths.get("src/main/java/org/movinite/app/PlayerActivity.java");
        String src = new String(Files.readAllBytes(p), StandardCharsets.UTF_8);
        int err = src.indexOf("private void onPlayError(");
        int retry = src.indexOf("SeekRecovery.reopenAtS(seekFromMs, seekToMs, titleDurMs())", err);
        int step = src.indexOf("PlayFallback.nextMode(", err);
        assertTrue(err > 0 && retry > err && retry < step);
        assertTrue(src.contains("seekFromMs >= 0 && !seekRetried && mode != null"));
        // a picture clears the pending seek, so a later unrelated error steps down as before
        assertTrue(src.contains("seekFromMs = -1; seekToMs = -1; seekRetried = false;"));
    }
}
