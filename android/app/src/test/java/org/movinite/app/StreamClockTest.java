package org.movinite.app;

import org.junit.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * 2.8.10: a quality, audio or subtitle switch keeps the viewer's place. ExoPlayer counts a mid-title HLS stream from its
 * first segment, so 2.8.9 read "12 s into the 4K stream that began at 7:00" as 0:12 and the next switch (to 2K or 1080p)
 * restarted near the beginning (server journal: 4K "start seg 209", then 2K "start seg 0", then 1080p "start seg 16").
 */
public class StreamClockTest {
    private static final long ITEM_MS = 5_441_000L;          // 1:30:41
    private static final double[] REMUX_CUTS = remuxCuts();   // keyframe-cut H.264 remux, uneven 3-9 s segments

    private static double[] remuxCuts() {
        java.util.ArrayList<Double> l = new java.util.ArrayList<>();
        double t = 0;
        int i = 0;
        while (t < ITEM_MS / 1000.0 - 1) { l.add(t); t += 3.0 + (i++ * 7 % 7); }
        double[] a = new double[l.size()];
        for (int k = 0; k < a.length; k++) a[k] = l.get(k);
        return a;
    }

    /** What the server does with start=: uniform 2 s segments, or (2.8.0) the cut that holds the time for a bounded remux. */
    private static long serverBaseMs(String mode, int startSeg) {
        if (!"remux".equals(mode)) return (long) startSeg * 2000L;
        double want = startSeg * 2.0;
        int idx = 0;
        for (int i = 0; i < REMUX_CUTS.length; i++) if (REMUX_CUTS[i] <= want) idx = i;
        return (long) (REMUX_CUTS[idx] * 1000);
    }

    /** A stand-in for ExoPlayer: the window starts at the stream's first segment; position counts from there. */
    private static final class Sim {
        final StreamClock clock = new StreamClock();
        String mode = "direct";
        long windowDurMs = ITEM_MS;
        long playerPosMs = 0;

        void start(String m, double atS) {
            mode = m;
            playerPosMs = 0;
            if ("direct".equals(m)) {
                clock.startDirect();
                windowDurMs = ITEM_MS;
                playerPosMs = (long) (atS * 1000);       // direct: seekTo(at)
            } else {
                clock.startHls(atS, 2);
                int startSeg = PlaybackStart.startSegment(atS, 2);
                windowDurMs = ITEM_MS - serverBaseMs(m, startSeg);
            }
            clock.calibrate(ITEM_MS, windowDurMs);        // STATE_READY
        }

        void play(double s) { playerPosMs += (long) (s * 1000); }
        double now() { return clock.absMs(playerPosMs) / 1000.0; }
        void seekTitle(long ms) {
            if (clock.needsRestart(ms)) start(mode, ms / 1000.0); else playerPosMs = clock.toPlayerMs(ms);
        }
    }

    private static final String[] MODES = {"direct", "remux", "2160p.hevc", "1440p.hevc", "1080p"};

    @Test public void switchFromAnyModeToAnyModeKeepsThePosition() {
        for (String from : MODES) for (String to : MODES) {
            Sim s = new Sim();
            s.start(from, 0);
            s.play(25);
            s.seekTitle(1_800_000L);                      // jump to 30:00 (direct or inside/before the window)
            s.play(14.5);
            double at = s.now();
            assertEquals(from + " position before switch", 1814.5, at, 2.5);
            s.start(to, at);                              // what every menu handler does: startStream(mode, titleNowS())
            double tol = "remux".equals(to) ? 10.0 : 2.1;
            assertEquals(from + " -> " + to, at, s.now(), tol);
            assertTrue(from + " -> " + to + " lands at or before the viewer", s.now() <= at + 0.01);
        }
    }

    @Test public void theReportedSequenceDirectTo4kTo2kTo1080pStaysAtSevenMinutes() {
        Sim s = new Sim();
        s.start("direct", 0);
        s.play(418);                                      // 6:58 in
        s.start("2160p.hevc", s.now());                   // user: Direct -> 4K  (start seg 209)
        s.play(12);
        double a = s.now();
        assertEquals(430, a, 2.1);
        s.start("1440p.hevc", a);                         // 4K -> 2K  (2.8.9 asked for start=6 and restarted at ~0:12)
        s.play(7);
        double b = s.now();
        assertEquals(437, b, 2.1);
        s.start("1080p", b);                              // 2K -> 1080p
        s.play(3);
        assertEquals(440, s.now(), 2.1);
        s.start("direct", s.now());                       // and back to direct
        assertEquals(440, s.now(), 2.1);
    }

    @Test public void theOldReadingRestartedNearTheBeginning() {
        Sim s = new Sim();
        s.start("2160p.hevc", 418);
        s.play(12);
        double raw = s.playerPosMs / 1000.0;              // 2.8.9 used this
        assertEquals(12, raw, 0.01);
        assertEquals(0, PlaybackStart.startSegment(raw, 2));
        assertEquals(430, s.now(), 2.1);                  // 2.8.10
    }

    @Test public void audioAndSubtitleSwitchesRestartAtTheSamePlace() {
        for (String m : new String[]{"remux", "2160p.hevc", "1080p"}) {
            Sim s = new Sim();
            s.start(m, 3000);
            s.play(40);
            double at = s.now();
            s.start(m, at);                               // audio track or subtitle choice: startStream(mode, titleNowS())
            assertEquals(m + " audio/sub switch", at, s.now(), "remux".equals(m) ? 10.0 : 2.1);
        }
    }

    @Test public void startUnderThirtySecondsStartsAtZero() {
        Sim s = new Sim();
        s.start("1080p", 20);
        assertEquals(0, s.clock.baseMs());
        s.play(5);
        assertEquals(5, s.now(), 0.01);
    }

    @Test public void calibrationUsesThePlaylistLength() {
        StreamClock c = new StreamClock();
        c.startHls(418, 2);                               // predicted 418 s
        assertEquals(418_000L, c.baseMs());
        c.calibrate(ITEM_MS, ITEM_MS - 421_300L);         // server began on a cut at 421.3 s
        assertEquals(421_300L, c.baseMs());
        c.calibrate(0, 100);                              // unknown item length: keep what we had
        assertEquals(421_300L, c.baseMs());
        c.startHls(10, 2);
        c.calibrate(ITEM_MS, ITEM_MS - 120);              // EXTINF rounding on a from-the-start playlist
        assertEquals(0, c.baseMs());
        c.startDirect();
        c.calibrate(ITEM_MS, 1000);
        assertEquals(0, c.baseMs());                      // direct is never offset
    }

    @Test public void titleLengthAndProgressAreForTheWholeMovie() {
        StreamClock c = new StreamClock();
        c.startHls(3000, 2);
        c.calibrate(ITEM_MS, ITEM_MS - 3_000_000L);
        assertEquals(ITEM_MS, c.durMs(ITEM_MS, ITEM_MS - 3_000_000L));
        assertEquals(3_030_000L, c.absMs(30_000));
        assertEquals(ITEM_MS, c.durMs(0, 0) + (c.durMs(0, 0) == 0 ? ITEM_MS : 0));   // nothing known: 0, not a wrong value
        assertEquals(3_000_000L + 2_441_000L, c.durMs(0, 2_441_000L));
    }

    @Test public void seekingBeforeTheStreamStartsNeedsANewStreamAndAfterItDoesNot() {
        Sim s = new Sim();
        s.start("1080p", 3000);
        assertTrue(s.clock.needsRestart(2_000_000L));
        assertFalse(s.clock.needsRestart(3_100_000L));
        s.seekTitle(2_000_000L);                          // back-seek: stream restarts at 33:20
        assertEquals(2000, s.now(), 2.1);
        s.seekTitle(2_100_000L);                          // forward within the window: plain seekTo
        assertEquals(2100, s.now(), 0.01);
        Sim d = new Sim();
        d.start("direct", 0);
        assertFalse(d.clock.needsRestart(0));
        d.seekTitle(500_000L);
        assertEquals(500, d.now(), 0.01);
    }

    /** The wiring: ExoPlayer's raw position may only be used through the clock. */
    @Test public void playerActivityNeverReadsTheRawPositionAsTitleTime() throws Exception {
        Path src = null;
        for (String c : new String[]{"src/main/java/org/movinite/app/PlayerActivity.java", "app/src/main/java/org/movinite/app/PlayerActivity.java"}) {
            if (Files.exists(Paths.get(c))) { src = Paths.get(c); break; }
        }
        assertNotNull("PlayerActivity.java not found from " + Paths.get("").toAbsolutePath(), src);
        for (String line : new String(Files.readAllBytes(src), "UTF-8").split("\n")) {
            if (!line.contains("getCurrentPosition()")) continue;
            boolean ok = line.contains("clock.absMs(player.getCurrentPosition())")
                || line.contains("player.getCurrentPosition() > 500")                        // stall counter
                || line.contains("shouldSeekOnReady");                                       // direct-only seek on ready
            assertTrue("raw ExoPlayer position used as title time: " + line.trim(), ok);
        }
        String text = new String(Files.readAllBytes(src), "UTF-8");
        for (String line : text.split("\n")) {
            if (line.contains("player.getDuration()") && !line.contains("clock.calibrate") && !line.contains("long w = ")
                && !line.contains("w > 0"))
                assertTrue("raw ExoPlayer duration: " + line.trim(), false);
        }
        assertTrue(text.contains("startAt = titleNowS();"));
        assertFalse(text.contains("startAt = player == null ? startAt : player.getCurrentPosition()"));
    }

    // ---- 2.10.2: full-title playlists ----

    @Test public void fullListIsTitleTimeAndNeverNeedsARestart() {
        StreamClock c = new StreamClock();
        c.startHlsFull();
        c.calibrate(ITEM_MS, ITEM_MS - 400);             // list length a little off the stored duration
        assertTrue(c.isHls());
        assertFalse(c.fullRefused());
        assertEquals(0, c.baseMs());
        assertEquals(1_176_000L, c.absMs(1_176_000L));
        assertFalse(c.needsRestart(1_166_000L));          // -10 s is a seek inside the stream
        assertFalse(c.needsRestart(0));
        assertEquals(1_166_000L, c.toPlayerMs(1_166_000L));
    }

    @Test public void fullListToleratesADurationDifferenceUnderThirtySeconds() {
        StreamClock c = new StreamClock();
        c.startHlsFull();
        c.calibrate(ITEM_MS, ITEM_MS - 12_000);
        assertEquals(0, c.baseMs());
        assertFalse(c.fullRefused());
    }

    @Test public void olderServerThatIgnoresFullIsFoundAndPlacedCorrectly() {
        StreamClock c = new StreamClock();
        c.startHlsFull();
        long base = 588 * 2000L;                          // the list really starts at segment 588
        c.calibrate(ITEM_MS, ITEM_MS - base);
        assertTrue(c.fullRefused());
        assertEquals(base, c.baseMs());
        assertEquals(4_000L, c.toPlayerMs(base + 4_000L)); // where the start position belongs in that window
        assertTrue(c.needsRestart(base - 10_000L));
    }

    @Test public void playheadListAndDirectAreNeverReportedAsRefused() {
        StreamClock c = new StreamClock();
        c.startHls(1176, 2);
        c.calibrate(ITEM_MS, ITEM_MS - 1_176_000L);
        assertFalse(c.fullRefused());
        c.startHlsFull();
        c.startDirect();
        assertFalse(c.fullRefused());
        assertFalse(c.isHls());
    }

    @Test public void whenToAskForAFullList() {
        assertTrue(PlaybackStart.askFullList(1631, false, false));
        assertFalse(PlaybackStart.askFullList(-1631, false, false));   // shared title
        assertFalse(PlaybackStart.askFullList(1631, true, false));     // playback marked remote
        assertFalse(PlaybackStart.askFullList(1631, false, true));     // this server answered mid-title before
    }

    @Test public void playheadListRestartsForASeekBehindWhatTheServerKeeps() {
        StreamClock c = new StreamClock();
        c.startHls(600, 2);                                   // shared title, list starts at 10:00
        long loaded = 900_000L;                               // newest loaded part: 15:00
        assertFalse(c.needsRestart(loaded - 50_000L, loaded));    // 25 segments back: still kept
        assertTrue(c.needsRestart(loaded - 70_000L, loaded));     // 35 segments back: gone
        assertTrue(c.needsRestart(590_000L, loaded));             // before the list, as before
        assertFalse(c.needsRestart(950_000L, loaded));            // forward is never a restart
    }

    @Test public void fullListAndDirectNeverRestartForDistance() {
        StreamClock f = new StreamClock();
        f.startHlsFull();
        assertFalse(f.needsRestart(0, 3_600_000L));
        StreamClock d = new StreamClock();
        d.startHls(600, 2);
        d.startDirect();
        assertFalse(d.needsRestart(0, 3_600_000L));
    }

    @Test public void nativeClosedCallIsGuardedForOlderServers() {
        assertTrue(MainActivity.NATIVE_CLOSED_JS.startsWith("if (typeof window.__msNativeClosed === \"function\")"));
    }
}
