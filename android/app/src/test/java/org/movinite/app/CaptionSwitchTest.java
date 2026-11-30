package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

/**
 * 2.9.3: caption on/off and track switches, including a PGS-only 4K title like
 * a title with only image/PGS subtitle tracks, and a title with a text sidecar.
 * These cases are shared by the phone and Android TV (same PlayerActivity).
 */
public class CaptionSwitchTest {

    private static JSONObject lotrPlayback() throws Exception {
        // Image/PGS tracks only, no text sidecar.
        JSONObject p = new JSONObject();
        JSONArray subs = new JSONArray();
        subs.put(track("s2", "English (SDH) (PGS)", "eng", "image", true));
        subs.put(track("s3", "French (PGS)", "fre", "image", true));
        p.put("subtitles", subs);
        p.put("direct", true);
        p.put("direct_maybe", true);
        p.put("remux", true);
        p.put("profiles", new JSONArray().put("1080p").put("720p"));
        p.put("hires", new JSONArray().put("2160p").put("1440p"));
        return p;
    }

    private static JSONObject odysseyPlayback() throws Exception {
        JSONObject p = new JSONObject();
        JSONArray subs = new JSONArray();
        subs.put(track("e0", "English", "eng", "text", false));
        subs.put(track("s2", "English (PGS)", "eng", "image", true));
        p.put("subtitles", subs);
        p.put("direct", false);
        p.put("remux", true);
        p.put("profiles", new JSONArray().put("1080p"));
        return p;
    }

    private static JSONObject track(String key, String label, String lang, String kind, boolean burn) throws Exception {
        JSONObject s = new JSONObject();
        s.put("key", key);
        s.put("label", label);
        s.put("lang", lang);
        s.put("kind", kind);
        s.put("burn", burn);
        return s;
    }

    @Test public void offOfTextSidecarDoesNotRestart() throws Exception {
        CaptionSwitch.Decision d = CaptionSwitch.decide("e0", "", "direct", odysseyPlayback(), "1080p");
        assertEquals(CaptionSwitch.Action.APPLY_TEXT, d.action);
        assertEquals("", d.subKey);
        assertFalse(d.burn);
        assertEquals("direct", d.mode);
    }

    @Test public void textTrackSwitchDoesNotRestart() throws Exception {
        JSONObject p = odysseyPlayback();
        p.getJSONArray("subtitles").put(track("e1", "Spanish", "spa", "text", false));
        CaptionSwitch.Decision d = CaptionSwitch.decide("e0", "e1", "1080p", p, "1080p");
        assertEquals(CaptionSwitch.Action.APPLY_TEXT, d.action);
        assertEquals("e1", d.subKey);
        assertFalse(d.burn);
        assertEquals("1080p", d.mode);
    }

    @Test public void offOfPgsRestartsWithoutBurnAndKeepsTheCurrentQuality() throws Exception {
        JSONObject p = lotrPlayback();
        for (String mode : new String[]{"direct", "remux", "2160p.hevc", "1440p", "1080p", "720p"}) {
            CaptionSwitch.Decision d = CaptionSwitch.decide("s2", null, mode, p, "2160p.hevc");
            assertEquals(mode, CaptionSwitch.Action.RESTART, d.action);
            assertEquals(mode, "", d.subKey);
            assertFalse(mode, d.burn);
            assertEquals("Off must stay on " + mode, mode, d.mode);
            assertEquals(0, CaptionSwitch.burnIndex(d.subKey));
        }
    }

    @Test public void offRestartsWhenTheStreamIsAlreadyBurnedEvenIfTheKeyWasCleared() throws Exception {
        CaptionSwitch.Decision d = CaptionSwitch.decide("", "", "1080p", lotrPlayback(), "2160p.hevc", true);
        assertEquals(CaptionSwitch.Action.RESTART, d.action);
        assertEquals("1080p", d.mode);
        assertFalse(d.burn);
    }

    @Test public void turningPgsOnRestartsAsTranscodeWithBurnIndex() throws Exception {
        CaptionSwitch.Decision d = CaptionSwitch.decide("", "s2", "direct", lotrPlayback(), "2160p.hevc");
        assertEquals(CaptionSwitch.Action.RESTART, d.action);
        assertEquals("s2", d.subKey);
        assertTrue(d.burn);
        assertEquals("2160p.hevc", d.mode);
        assertEquals(2, CaptionSwitch.burnIndex(d.subKey));
        assertTrue(QualityMenu.validMode(d.mode));
        assertFalse("null".equals(d.mode));

        d = CaptionSwitch.decide("", "s2", "1440p", lotrPlayback(), "2160p.hevc");
        assertEquals("1440p", d.mode);
        assertTrue(d.burn);
    }

    @Test public void nullAndLiteralNullKeysMeanOff() {
        assertEquals("", CaptionSwitch.normalizeKey(null));
        assertEquals("", CaptionSwitch.normalizeKey(""));
        assertEquals("", CaptionSwitch.normalizeKey("null"));
        assertEquals("", CaptionSwitch.normalizeKey("NULL"));
        assertEquals("s2", CaptionSwitch.normalizeKey("s2"));
    }

    @Test public void nullSubtitleEntriesAreIgnoredAndDoNotLookLikeBurn() throws Exception {
        JSONObject p = lotrPlayback();
        p.getJSONArray("subtitles").put(JSONObject.NULL);
        assertFalse(CaptionSwitch.isBurnTrack(p, "e0"));
        assertTrue(CaptionSwitch.isBurnTrack(p, "s2"));
        CaptionSwitch.Decision d = CaptionSwitch.decide("", "", "direct", p, "1080p");
        assertEquals(CaptionSwitch.Action.APPLY_TEXT, d.action);
    }

    @Test public void leaveBurnKeepsRemuxWhenAlreadyOnRemux() throws Exception {
        JSONObject p = odysseyPlayback(); // remux, not direct
        CaptionSwitch.Decision d = CaptionSwitch.decide("s2", "", "remux", p, "1080p");
        assertEquals(CaptionSwitch.Action.RESTART, d.action);
        assertEquals("remux", d.mode);
        assertFalse(d.burn);
    }

    @Test public void textOffOnATranscodeStaysInPlace() throws Exception {
        CaptionSwitch.Decision d = CaptionSwitch.decide("e0", "", "1080p", odysseyPlayback(), "1080p");
        assertEquals(CaptionSwitch.Action.APPLY_TEXT, d.action);
        assertEquals("1080p", d.mode);
        assertFalse(d.burn);
    }

    @Test public void neverBuildsANullOrHlsNullMode() throws Exception {
        CaptionSwitch.Decision d = CaptionSwitch.decide("s2", "s3", null, lotrPlayback(), "not-a-mode");
        assertTrue(QualityMenu.validMode(d.mode));
        assertFalse(d.mode.contains("null"));
    }

    @Test public void langOfTextTrack() throws Exception {
        assertEquals("eng", CaptionSwitch.langOf(odysseyPlayback(), "e0"));
        assertEquals("", CaptionSwitch.langOf(odysseyPlayback(), ""));
        assertEquals("", CaptionSwitch.langOf(lotrPlayback(), "missing"));
    }

    @Test public void playFromStartResolutionStillHonorsFromStart() {
        // Same helper the player uses for Play from start: unchanged by the caption fix.
        assertEquals(0, PlaybackStart.resolveStart(true, 0, 4743), 0.01);
        assertEquals(4743, PlaybackStart.resolveStart(false, 0, 4743), 0.01);
        assertEquals(12, PlaybackStart.resolveStart(false, 12, 4743), 0.01);
    }

    @Test public void qualityModesStayValidOnBothServerLines() {
        // Stream URLs built after a quality switch or a burn restart must be
        // ones both server 2.8.2 and 2.8.3 accept (the path is the same; 2.8.3
        // only changes how ffmpeg seeks inside a transcode).
        for (String m : new String[]{"direct", "remux", "1080p", "720p", "2160p.hevc", "1440p"}) {
            assertTrue(m, QualityMenu.validMode(m));
        }
        assertFalse(QualityMenu.validMode(null));
        assertFalse(QualityMenu.validMode("null"));
        assertFalse(QualityMenu.validMode("hls/null"));
    }
}
