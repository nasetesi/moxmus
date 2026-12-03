package org.movinite.app;

import org.junit.Test;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class ShareWaitTest {
    private static Map<String, List<String>> h(String k, String v) {
        Map<String, List<String>> m = new HashMap<>();
        m.put(null, Collections.singletonList("HTTP/1.1 503"));
        m.put(k, Arrays.asList(v));
        return m;
    }

    @Test public void onlyFor503() {
        assertTrue(ShareWait.applies(503));
        assertFalse(ShareWait.applies(500));
        assertFalse(ShareWait.applies(404));
        assertFalse(ShareWait.applies(null));
    }

    @Test public void readsTheServersSentence() {
        byte[] body = "{\"detail\":\"The share Movies is not answering right now.\"}".getBytes(StandardCharsets.UTF_8);
        assertEquals("The share Movies is not answering right now.", ShareWait.detail(body));
    }

    @Test public void plainSentenceWhenBodyIsNotJson() {
        assertEquals(ShareWait.FALLBACK_TEXT, ShareWait.detail("<html>503</html>".getBytes(StandardCharsets.UTF_8)));
        assertEquals(ShareWait.FALLBACK_TEXT, ShareWait.detail(new byte[0]));
        assertEquals(ShareWait.FALLBACK_TEXT, ShareWait.detail(null));
        assertEquals(ShareWait.FALLBACK_TEXT, ShareWait.detail("{\"detail\":\"\"}".getBytes(StandardCharsets.UTF_8)));
    }

    @Test public void retryAfterIsReadAndBounded() {
        assertEquals(30, ShareWait.retryAfterS(h("Retry-After", "30")));
        assertEquals(30, ShareWait.retryAfterS(h("retry-after", " 30 ")));
        assertEquals(ShareWait.MIN_S, ShareWait.retryAfterS(h("Retry-After", "0")));
        assertEquals(ShareWait.MAX_S, ShareWait.retryAfterS(h("Retry-After", "3600")));
        assertEquals(ShareWait.DEFAULT_S, ShareWait.retryAfterS(h("Retry-After", "Wed, 21 Oct 2026 07:28:00 GMT")));
        assertEquals(ShareWait.DEFAULT_S, ShareWait.retryAfterS(h("Other", "1")));
        assertEquals(ShareWait.DEFAULT_S, ShareWait.retryAfterS(null));
    }

    @Test public void messageNamesTheWait() {
        assertEquals("X.\nTrying again in 30 s (2 of 4)", ShareWait.message("X.", 30, 2));
    }
}
