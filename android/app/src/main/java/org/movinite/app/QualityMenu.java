package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * 2.8.9: what the player's gear > Quality menu lists, built without touching any view so it can be tested.
 * Every entry carries the mode string that goes into the stream URL ("direct", "remux", "2160p.hevc", "1080p", ...).
 * 2.8.8 and older built these rows with an anonymous Row subclass whose initializer read {@code this.key = key}; inside
 * that class {@code key} is the (still null) inherited field, not the local, so every transcode row had a null mode and
 * the player asked for /hls/null/index.m3u8 (HTTP 400 "Unknown quality") the moment any quality was picked.
 */
final class QualityMenu {
    private QualityMenu() {}

    static final class Entry {
        final String label;
        final String key;
        final boolean selected;

        Entry(String label, String key, boolean selected) {
            this.label = label;
            this.key = key;
            this.selected = selected;
        }
    }

    static String label(String m) {
        if ("direct".equals(m)) return "Direct play";
        if ("remux".equals(m)) return "Remux (original video)";
        if (m != null && m.contains("2160")) return "Transcode 4K" + (m.contains("hevc") ? " HEVC" : "");
        if (m != null && m.contains("1440")) return "Transcode 2K" + (m.contains("hevc") ? " HEVC" : "");
        return "Transcode " + (m == null ? "" : m.replace(".hevc", " HEVC"));
    }

    /** True for a mode string the server understands. */
    static boolean validMode(String m) {
        return m != null && m.matches("direct|remux|(360|480|720|1080|1440|2160)p(\\.hevc)?");
    }

    static List<Entry> entries(JSONObject p, JSONObject caps, String mode) {
        List<Entry> out = new ArrayList<>();
        if (p == null) return out;
        if (p.optBoolean("direct") || p.optBoolean("direct_maybe"))
            out.add(new Entry("Original (direct play)", "direct", "direct".equals(mode)));
        if (p.optBoolean("remux"))
            out.add(new Entry("Original (remux)", "remux", "remux".equals(mode)));
        boolean hevc = caps != null && caps.optBoolean("hevc");
        JSONArray hi = p.optJSONArray("hires");
        for (int n = 0; hi != null && n < hi.length(); n++) {
            String h = hi.optString(n);
            if ("2160p".equals(h) && !Caps.menuAllows4k(caps)) continue;   // 4K only on a phone that can show it
            String key = hevc ? h + ".hevc" : h;
            String lab = label(key);
            JSONObject fk = p.optJSONObject("fourk");
            if ("2160p".equals(h) && fk != null && fk.optBoolean("busy")) lab += " \u00b7 busy, starts at 2K";
            out.add(new Entry(lab, key, key.equals(mode)));
        }
        JSONArray pr = p.optJSONArray("profiles");
        for (int n = 0; pr != null && n < pr.length(); n++) {
            String key = pr.optString(n);
            out.add(new Entry(label(key), key, key.equals(mode)));
        }
        return out;
    }
}
