package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import static org.junit.Assert.*;

public class PlayReportTest {
    @Test public void reportPostsToTheSingularEndpoint() {
        assertEquals("/api/playback/report", PlayReport.PATH);
    }

    @Test public void fatalErrorBodyIsClean() throws Exception {
        JSONObject o = PlayReport.build(
            -12, "Example Film", "2160p.hevc", true, "fatal",
            "phone", false, "Movinite-Android/2.8.3", 3120, 3840, true,
            42.5, 3, 5.0, PlayReport.fatalError("ERROR_CODE_IO_BAD_HTTP_STATUS · HTTP 500"));
        assertEquals(-12, o.getLong("item"));
        assertEquals("Example Film", o.getString("title"));
        assertEquals("2160p.hevc", o.getString("mode"));
        assertTrue(o.getBoolean("shared"));
        assertEquals("fatal", o.getString("reason"));
        JSONObject dev = o.getJSONObject("device");
        assertEquals("phone", dev.getString("kind"));
        assertFalse(dev.getBoolean("webview"));
        assertTrue(dev.getBoolean("hevc"));
        assertEquals(3120, dev.getInt("disp"));
        assertEquals(3840, dev.getInt("dec"));
        assertEquals(3, o.getInt("stalls"));
        JSONArray errs = o.getJSONArray("errors");
        assertEquals(1, errs.length());
        assertTrue(errs.getJSONObject(0).getBoolean("fatal"));
        String s = o.toString();
        assertFalse(s.contains("cookie"));
        assertFalse(s.contains("ticket"));
        assertFalse(s.toLowerCase().contains("password"));
    }
}
