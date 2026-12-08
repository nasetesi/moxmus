package org.movinite.app;

import org.json.JSONObject;
import org.junit.Test;

import static org.junit.Assert.*;

public class CapsTest {
    @Test
    public void queryIncludesNativeAndFlags() throws Exception {
        JSONObject o = new JSONObject();
        o.put("hevc", true);
        o.put("hevc10", true);
        o.put("ac3", true);
        o.put("eac3", true);
        o.put("dts", true);
        o.put("truehd", false);
        o.put("hdr10", true);
        o.put("hlg", true);
        o.put("dv", false);
        o.put("av1", true);
        o.put("maxh", 2160);
        o.put("maxHevc", 2160);
        String q = Caps.asQuery(o);
        assertTrue(q.startsWith("native=1"));
        assertTrue(q.contains("hevc=1"));
        assertTrue(q.contains("hevc10=1"));
        assertTrue(q.contains("ac3=1"));
        assertTrue(q.contains("eac3=1"));
        assertTrue(q.contains("dts=1"));
        assertFalse(q.contains("truehd=1"));
        assertTrue(q.contains("hdr10=1"));
        assertTrue(q.contains("hlg=1"));
        assertFalse(q.contains("dv=1"));
        assertTrue(q.contains("av1=1"));
        assertTrue(q.contains("acopy=1"));
        assertTrue(q.contains("surr=6"));
        assertTrue(q.contains("maxh=2160"));
        assertTrue(q.contains("dec=3840"));
    }

    @Test
    public void emptyCapsStillNative() throws Exception {
        String q = Caps.asQuery(new JSONObject());
        assertEquals("native=1", q);
        assertFalse(q.contains("hevc=1"));
    }

    @Test
    public void versionMatchesRelease() {
        assertEquals("2.10.8", BuildConfigInfo.VERSION);
    }

    @Test
    public void queryIncludesSoftAndRawDisplay() throws Exception {
        JSONObject o = new JSONObject();
        o.put("hevc", true);
        o.put("maxh", 1440);
        o.put("disp", 3120);
        o.put("maxHevc", 2160);
        o.put("soft", true);
        String q = Caps.asQuery(o);
        assertTrue(q.contains("native=1"));
        assertTrue(q.contains("hevc=1"));
        assertTrue(q.contains("soft=1"));
        assertTrue(q.contains("disp=3120"));
        assertTrue(q.contains("maxh=1440"));
        assertTrue(q.contains("dec=3840"));
    }

    @Test
    public void offer4kRequiresDecoderAndAHighResPanel() {
        assertTrue(Caps.offer4k(3120, true));   // S24 Ultra class
        assertTrue(Caps.offer4k(3840, true));   // 4K television
        assertFalse(Caps.offer4k(3120, false)); // no 4K HEVC decoder
        assertFalse(Caps.offer4k(1280, true));  // 720p panel
        assertFalse(Caps.offer4k(0, true));
        assertEquals(3120, Caps.longEdge(1440, 3120));
    }

    @Test
    public void parseWxHAcceptsPhysicalPanelStrings() {
        assertArrayEquals(new int[]{3840, 2160}, Caps.parseWxH("3840x2160"));
        assertArrayEquals(new int[]{3840, 2160}, Caps.parseWxH(" 3840X2160 "));
        assertNull(Caps.parseWxH(null));
        assertNull(Caps.parseWxH(""));
        assertNull(Caps.parseWxH("1920"));
        assertNull(Caps.parseWxH("88x88"));
    }

    @Test
    public void televisionPanelUsesSysDisplaySizeWhenTheUiIs1080p() {
        // Philips 4K TV (Funai sindap): Display mode is 1920×1080, sys.display-size is 3840×2160.
        int[] panel = Caps.televisionPanel(1920, 1080, true, "3840x2160");
        assertEquals(3840, panel[0]);
        assertEquals(2160, panel[1]);
        assertEquals(2160, Caps.binHeight(panel[1]));
        // A real 1080p television is left at 1920.
        int[] hd = Caps.televisionPanel(1920, 1080, true, "1920x1080");
        assertEquals(1920, hd[0]);
        assertEquals(1080, hd[1]);
        int[] missing = Caps.televisionPanel(1920, 1080, true, "");
        assertEquals(1920, missing[0]);
        assertEquals(1080, missing[1]);
    }

    @Test
    public void televisionPanelIgnoresSysSizeOnPhones() {
        // S24 Ultra class: Display long edge 3120. Even if sys.display-size were set, ignore it.
        int[] panel = Caps.televisionPanel(3120, 1440, false, "3840x2160");
        assertEquals(3120, panel[0]);
        assertEquals(1440, panel[1]);
        org.json.JSONObject o = new org.json.JSONObject();
        try {
            o.put("hevc", true);
            o.put("maxh", 1440);
            o.put("disp", 3120);
            o.put("maxHevc", 2160);
            o.put("soft", true);
            o.put("soft4k", true);
        } catch (Exception e) { throw new RuntimeException(e); }
        String q = Caps.asQuery(o);
        assertTrue(q.contains("disp=3120"));
        assertTrue(q.contains("soft=2"));
        assertTrue(q.contains("dec=3840"));
        assertFalse(q.contains("disp=3840"));
    }

    /** 2.9.7: Android 9+ televisions (Sony BRAVIA) publish vendor.display-size, not sys.display-size. */
    @Test public void panelSizeFallsBackToTheVendorProperty() {
        assertEquals("3840x2160", Caps.firstPanelSize("", "3840x2160"));
        assertEquals("3840x2160", Caps.firstPanelSize("3840x2160", "1920x1080"));
        assertEquals("", Caps.firstPanelSize("", null, "junk"));
        int[] p = Caps.televisionPanel(1920, 1080, true, Caps.firstPanelSize("", "3840x2160"));
        assertEquals(3840, p[0]);
        assertEquals(2160, p[1]);
    }
}
