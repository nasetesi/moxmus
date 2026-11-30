package org.movinite.app;

import org.json.JSONObject;
import org.junit.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * 2.8.9: picking a quality in gear > Quality must give a real mode ("2160p.hevc"), never null. 2.8.8 and older built the
 * rows with an anonymous subclass whose initializer read the inherited (null) key, so the player asked for
 * /hls/null/index.m3u8 and the server answered 400 "Unknown quality" (the S24 Ultra's "ERROR_CODE_IO_BAD_HTTP_STATUS").
 */
public class QualityMenuTest {
    private static final String PB = "{\"direct\":true,\"remux\":true,\"hires\":[\"2160p\",\"1440p\"],"
        + "\"profiles\":[\"1080p\",\"720p\",\"480p\"],\"fourk\":{\"max_streams\":2,\"active\":0,\"busy\":false}}";
    private static final String PHONE4K = "{\"hevc\":true,\"soft\":true,\"soft4k\":true}";

    private static String keys(List<QualityMenu.Entry> es) {
        StringBuilder b = new StringBuilder();
        for (QualityMenu.Entry e : es) b.append(e.key).append(',');
        return b.toString();
    }

    @Test public void everyRowHasAValidModeKey() throws Exception {
        List<QualityMenu.Entry> es = QualityMenu.entries(new JSONObject(PB), new JSONObject(PHONE4K), "direct");
        assertEquals("direct,remux,2160p.hevc,1440p.hevc,1080p,720p,480p,", keys(es));
        for (QualityMenu.Entry e : es) {
            assertNotNull(e.label, e.key);
            assertTrue(e.key, QualityMenu.validMode(e.key));
        }
        assertTrue(es.get(0).selected);
        assertEquals("Transcode 4K HEVC", es.get(2).label);
    }

    @Test public void switchingBetweenDirectFourKTwoKAndBack() throws Exception {
        JSONObject pb = new JSONObject(PB), caps = new JSONObject(PHONE4K);
        String mode = "direct";
        for (String want : new String[]{"2160p.hevc", "direct", "1440p.hevc", "2160p.hevc", "1080p", "remux", "2160p.hevc"}) {
            String got = null;
            for (QualityMenu.Entry e : QualityMenu.entries(pb, caps, mode)) if (e.key.equals(want)) got = e.key;
            assertEquals("row for " + want + " from " + mode, want, got);
            assertTrue(QualityMenu.validMode(got));
            mode = got;
            // the row for the mode we are in is the selected one
            int sel = 0;
            for (QualityMenu.Entry e : QualityMenu.entries(pb, caps, mode)) if (e.selected) { sel++; assertEquals(mode, e.key); }
            assertEquals(1, sel);
        }
        // Auto (the player's default pick for a phone) is 2K HEVC, a real mode too
        assertEquals("1440p.hevc", PlayFallback.firstTranscode(pb, caps));
        assertTrue(QualityMenu.validMode(PlayFallback.firstTranscode(pb, caps)));
    }

    @Test public void fourKRowOnlyWhereThePhoneAllowsIt() throws Exception {
        JSONObject pb = new JSONObject(PB);
        assertFalse(keys(QualityMenu.entries(pb, new JSONObject("{\"hevc\":true,\"soft\":true}"), "direct")).contains("2160p"));
        assertTrue(keys(QualityMenu.entries(pb, new JSONObject("{\"hevc\":true}"), "direct")).contains("2160p.hevc"));   // television
        assertTrue(keys(QualityMenu.entries(pb, new JSONObject("{\"soft\":true,\"soft4k\":true}"), "direct")).contains("2160p,"));   // H.264 only
        JSONObject busy = new JSONObject(PB);
        busy.getJSONObject("fourk").put("busy", true);
        assertTrue(QualityMenu.entries(busy, new JSONObject(PHONE4K), "direct").get(2).label.contains("busy"));
        assertEquals(0, QualityMenu.entries(null, new JSONObject(PHONE4K), "direct").size());
    }

    @Test public void modeValidation() {
        for (String ok : new String[]{"direct", "remux", "2160p.hevc", "2160p", "1440p.hevc", "1080p", "360p"}) assertTrue(ok, QualityMenu.validMode(ok));
        for (String bad : new String[]{null, "", "null", "4k", "2160p.h264", "hevc", "1080p.hevc.hevc"}) assertFalse(String.valueOf(bad), QualityMenu.validMode(bad));
    }

    /** The 2.8.8 bug was a source pattern: an anonymous Row whose initializer assigns this.key from a same-named local. */
    @Test public void noAnonymousRowAssignsItsOwnKey() throws Exception {
        Path src = null;
        for (String c : new String[]{"src/main/java/org/movinite/app/PlayerActivity.java", "app/src/main/java/org/movinite/app/PlayerActivity.java"}) {
            if (Files.exists(Paths.get(c))) { src = Paths.get(c); break; }
        }
        assertNotNull("PlayerActivity.java not found from " + Paths.get("").toAbsolutePath(), src);
        String text = new String(Files.readAllBytes(src), "UTF-8");
        assertFalse("anonymous Row { { this.key = ... } } reads the inherited null key", text.matches("(?s).*new Row\\([^;]*\\) *\\{ *\\{ *this\\.key *=.*"));
    }
}
