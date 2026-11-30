package org.movinite.app;

import org.json.JSONObject;

import java.util.Locale;

/**
 * 2.8.4: labels and formatters for the phone Minimal player chrome
 * (title meta, quality badge, remaining time, playback speed).
 */
final class PlayerChrome {
    static final float[] SPEEDS = { 0.75f, 1f, 1.25f, 1.5f, 2f };

    private PlayerChrome() {}

    static String fmt(long ms) {
        long s = Math.max(0, ms / 1000);
        long h = s / 3600, m = (s % 3600) / 60, sec = s % 60;
        return h > 0 ? String.format(Locale.US, "%d:%02d:%02d", h, m, sec)
                     : String.format(Locale.US, "%d:%02d", m, sec);
    }

    /** Signed remaining time for the right-hand clock, e.g. "-2:22:06". Empty when duration is unknown. */
    static String remaining(long positionMs, long durationMs) {
        if (durationMs <= 0) return "";
        long left = Math.max(0, durationMs - Math.max(0, positionMs));
        return "-" + fmt(left);
    }

    static String runtimeLabel(double durationSec) {
        if (durationSec <= 0) return "";
        long totalMin = Math.max(1, Math.round(durationSec / 60.0));
        if (durationSec < 30) totalMin = Math.max(0, Math.round(durationSec / 60.0));
        if (totalMin < 60) return totalMin + " min";
        long hr = totalMin / 60;
        long min = totalMin % 60;
        if (min == 0) return hr + " hr";
        return hr + " hr " + min + " min";
    }

    static String metaLine(int year, double durationSec) {
        String runtime = runtimeLabel(durationSec);
        if (year > 0 && !runtime.isEmpty()) return year + "  ·  " + runtime;
        if (year > 0) return String.valueOf(year);
        return runtime;
    }

    /** Movie title without a trailing year; episodes keep show · SxEx · title. */
    static String displayTitle(JSONObject item) {
        if (item == null) return "";
        if ("episode".equals(item.optString("kind"))) {
            return item.optString("show") + " · S" + item.optInt("season") + "E" + item.optInt("episode")
                + " · " + item.optString("title");
        }
        return item.optString("title");
    }

    /** Short badge for the current offer: 2K, 4K, 1080p, Direct. */
    static String qualityBadge(String mode) {
        if (mode == null || mode.isEmpty()) return "";
        if ("direct".equals(mode) || "remux".equals(mode)) return "Direct";
        if (mode.contains("2160")) return "4K";
        if (mode.contains("1440")) return "2K";
        if (mode.contains("1080")) return "1080p";
        if (mode.contains("720")) return "720p";
        if (mode.contains("480")) return "480p";
        String s = mode.replace(".hevc", "").replace(".hdr", "");
        return s.isEmpty() ? "" : s;
    }

    static String speedLabel(float speed) {
        float s = sanitizeSpeed(speed);
        if (Math.abs(s - Math.round(s)) < 0.001f)
            return ((int) Math.round(s)) + "\u00d7";
        if (Math.abs(s * 100 - Math.round(s * 100)) < 0.01f && Math.round(s * 100) % 10 == 0)
            return String.format(Locale.US, "%.1f\u00d7", s);
        return String.format(Locale.US, "%s\u00d7", Float.toString(s));
    }

    static float sanitizeSpeed(float speed) {
        if (Float.isNaN(speed) || Float.isInfinite(speed)) return 1f;
        float best = 1f, dist = Float.MAX_VALUE;
        for (float option : SPEEDS) {
            float d = Math.abs(option - speed);
            if (d < dist) { dist = d; best = option; }
        }
        // honor a nearby custom value only if it's already one of the steps
        return best;
    }
}
