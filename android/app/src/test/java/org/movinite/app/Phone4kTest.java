package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.util.HashSet;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** 2.8.8: 4K transcode on a high-resolution phone (S24 Ultra class), only when the panel, the decoder and the server agree. */
public class Phone4kTest {
    @Test public void phoneNeedsA3000pxPanelAndA4kHevcDecoder() {
        assertTrue(Caps.offer4kPhone(3120, true));      // S24 Ultra at full resolution
        assertFalse(Caps.offer4kPhone(2340, true));     // a 2340 px panel is a 2K phone
        assertFalse(Caps.offer4kPhone(3120, false));    // no 4K HEVC decoder
        assertFalse(Caps.offer4kPhone(0, true));
        assertTrue(Caps.offer4k(3840, true));           // the television rule is unchanged
    }

    @Test public void queryAsksForSoftTwoOnlyOnA4kPhone() throws Exception {
        JSONObject o = new JSONObject();
        o.put("hevc", true); o.put("disp", 3120); o.put("maxHevc", 2160); o.put("soft", true); o.put("soft4k", true);
        String q = Caps.asQuery(o);
        assertTrue(q, q.contains("soft=2"));
        assertTrue(q, q.contains("disp=3120"));
        assertTrue(q, q.contains("dec=3840"));
        o.put("soft4k", false);
        q = Caps.asQuery(o);
        assertTrue(q, q.contains("soft=1") && !q.contains("soft=2"));
        o.put("soft", false);
        assertFalse(Caps.asQuery(o).contains("soft="));   // television: no soft flag at all
    }

    @Test public void qualityMenuListsFourKOnlyWhereAllowed() throws Exception {
        assertTrue(Caps.menuAllows4k(new JSONObject("{\"soft\":true,\"soft4k\":true}")));
        assertFalse(Caps.menuAllows4k(new JSONObject("{\"soft\":true,\"soft4k\":false}")));
        assertFalse(Caps.menuAllows4k(new JSONObject("{\"soft\":true}")));
        assertTrue(Caps.menuAllows4k(new JSONObject("{\"soft\":false}")));      // television
        assertFalse(Caps.menuAllows4k(null));
    }

    @Test public void aPhoneStartsAt2kEvenWhenTheServerOffers4k() throws Exception {
        JSONArray hi = new JSONArray("[\"2160p\",\"1440p\"]");
        assertEquals("1440p", PlayFallback.preferredHires(hi, true));
        assertEquals("2160p", PlayFallback.preferredHires(hi, false));            // a television takes the best
        assertEquals("2160p", PlayFallback.preferredHires(new JSONArray("[\"2160p\"]"), true));   // 4K is all there is
        assertEquals(null, PlayFallback.preferredHires(new JSONArray("[]"), true));
        JSONObject pb = new JSONObject("{\"hires\":[\"2160p\",\"1440p\"],\"profiles\":[\"1080p\"],\"remux\":false}");
        assertEquals("1440p.hevc", PlayFallback.firstTranscode(pb, new JSONObject("{\"hevc\":true,\"soft\":true,\"soft4k\":true}")));
        assertEquals("2160p.hevc", PlayFallback.firstTranscode(pb, new JSONObject("{\"hevc\":true}")));
    }

    @Test public void aPhoneThatCannotHold4kStepsDownTo2kNotTo4kH264() throws Exception {
        JSONObject pb = new JSONObject("{\"hires\":[\"2160p\",\"1440p\"],\"profiles\":[\"1080p\"],\"remux\":false}");
        JSONObject phone = new JSONObject("{\"hevc\":true,\"soft\":true,\"soft4k\":true}");
        Set<String> tried = new HashSet<>();
        tried.add("2160p.hevc");
        assertEquals("1440p.hevc", PlayFallback.nextMode("2160p.hevc", pb, phone, tried));
        // a television keeps the old step (same size, H.264)
        assertEquals("2160p", PlayFallback.nextMode("2160p.hevc", pb, new JSONObject("{\"hevc\":true}"), tried));
        // without a 2K tier on offer the old rule applies
        JSONObject only4k = new JSONObject("{\"hires\":[\"2160p\"],\"profiles\":[\"1080p\"]}");
        assertEquals("2160p", PlayFallback.nextMode("2160p.hevc", only4k, phone, tried));
    }

}
