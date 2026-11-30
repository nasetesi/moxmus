package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * 2.8.2: body for POST /api/playback/report (the admin list is GET /api/playback/reports).
 * Pure JSON so tests can run on the JVM. Never includes cookies, tickets or file paths.
 */
final class PlayReport {
    private PlayReport() {}

    static final String PATH = "/api/playback/report";

    static JSONObject build(long itemId, String title, String mode, boolean shared, String reason,
                            String deviceKind, boolean webview, String ua, int disp, int dec, boolean hevc,
                            double playS, int stalls, double stallS, JSONArray errors) {
        JSONObject o = new JSONObject();
        try {
            o.put("item", itemId);
            if (title != null && !title.isEmpty()) o.put("title", title);
            if (mode != null && !mode.isEmpty()) o.put("mode", mode);
            o.put("shared", shared);
            if (reason != null && !reason.isEmpty()) o.put("reason", reason);
            JSONObject dev = new JSONObject();
            dev.put("kind", deviceKind == null || deviceKind.isEmpty() ? "phone" : deviceKind);
            dev.put("webview", webview);
            if (ua != null && !ua.isEmpty()) dev.put("ua", ua);
            if (disp > 0) dev.put("disp", disp);
            if (dec > 0) dev.put("dec", dec);
            dev.put("hevc", hevc);
            o.put("device", dev);
            o.put("play_s", playS);
            o.put("stalls", stalls);
            o.put("stall_s", stallS);
            if (errors != null) o.put("errors", errors);
        } catch (Exception ignored) { }
        return o;
    }

    static JSONArray fatalError(String details) {
        JSONArray a = new JSONArray();
        try {
            JSONObject e = new JSONObject();
            e.put("details", details == null ? "" : details);
            e.put("n", 1);
            e.put("fatal", true);
            a.put(e);
        } catch (Exception ignored) { }
        return a;
    }
}
