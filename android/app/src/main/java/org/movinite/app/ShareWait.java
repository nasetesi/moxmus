package org.movinite.app;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

/**
 * 2.9.10: server 2.9.4+ answers 503 with a JSON "detail" sentence and Retry-After when the share
 * that holds a title has stopped answering. The player shows the sentence and tries the same
 * stream again after the stated time, instead of spinning or dropping to another quality at once.
 */
final class ShareWait {
    static final int MAX_TRIES = 4;
    static final int DEFAULT_S = 30, MIN_S = 5, MAX_S = 120;
    static final String FALLBACK_TEXT = "The storage for this title is not answering.";

    private ShareWait() {}

    static boolean applies(Integer httpStatus) { return httpStatus != null && httpStatus == 503; }

    /** The server's sentence, or a plain one when the body is not the expected JSON. */
    static String detail(byte[] body) {
        try {
            if (body != null && body.length > 0) {
                JSONObject o = new JSONObject(new String(body, StandardCharsets.UTF_8));
                String d = o.optString("detail", "").trim();
                if (!d.isEmpty()) return d.length() > 200 ? d.substring(0, 200) : d;
            }
        } catch (Exception ignored) { }
        return FALLBACK_TEXT;
    }

    static int retryAfterS(Map<String, List<String>> headers) {
        if (headers != null) {
            for (Map.Entry<String, List<String>> e : headers.entrySet()) {
                if (e.getKey() == null || !"retry-after".equalsIgnoreCase(e.getKey())) continue;
                List<String> v = e.getValue();
                if (v == null || v.isEmpty() || v.get(0) == null) break;
                try {
                    return Math.max(MIN_S, Math.min(MAX_S, Integer.parseInt(v.get(0).trim())));
                } catch (NumberFormatException ignored) { break; }
            }
        }
        return DEFAULT_S;
    }

    static String message(String detail, int waitS, int attempt) {
        return detail + "\nTrying again in " + waitS + " s (" + attempt + " of " + MAX_TRIES + ")";
    }
}
