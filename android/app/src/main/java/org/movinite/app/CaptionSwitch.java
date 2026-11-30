package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * 2.9.3: whether a captions-menu pick can be applied in place, or needs a new stream.
 *
 * Turning text (sidecar / embedded text) captions off, or switching among text tracks, must not
 * rebuild the video: on a 4K direct-play title that restart was crashing the phone player, and
 * the captions looked stuck on. Image / PGS tracks are burned into the transcode, so those still
 * have to restart, without {@code &burn=} when going back to Off. Matches the Roku 1.0.3+ rule.
 */
final class CaptionSwitch {
    private CaptionSwitch() {}

    enum Action {
        /** Only the text renderer / preferred language changes. The video URL stays the same. */
        APPLY_TEXT,
        /** Entering or leaving a burned-in (image / PGS) track. Start a new stream. */
        RESTART
    }

    static final class Decision {
        final Action action;
        final String subKey;
        final String mode;
        final boolean burn;

        private Decision(Action action, String subKey, String mode, boolean burn) {
            this.action = action;
            this.subKey = subKey == null ? "" : subKey;
            this.mode = mode;
            this.burn = burn;
        }
    }

    /** Empty / "null" (the old menu-row bug) all mean Off. */
    static String normalizeKey(String key) {
        if (key == null) return "";
        String k = key.trim();
        if (k.isEmpty() || "null".equalsIgnoreCase(k)) return "";
        return k;
    }

    static boolean isBurnTrack(JSONObject playback, String key) {
        String k = normalizeKey(key);
        if (k.isEmpty() || playback == null) return false;
        JSONArray subs = playback.optJSONArray("subtitles");
        for (int i = 0; subs != null && i < subs.length(); i++) {
            JSONObject s = subs.optJSONObject(i);
            if (s == null) continue;
            if (k.equals(s.optString("key")) && (s.optBoolean("burn") || "image".equals(s.optString("kind"))))
                return true;
        }
        return false;
    }

    private static final java.util.regex.Pattern EN_WORD =
        java.util.regex.Pattern.compile("(^|[^a-z])(en|eng)([^a-z]|$)");

    /**
     * 2.9.7: an English subtitle track. The language code is checked first; a track with no code
     * is judged by its label ("English", "English SDH", "eng", "Movie.en"). A sidecar file the
     * server could not name at all (label "External", no language) is kept: it is the file the
     * owner put next to the movie. SDH and forced English variants count.
     */
    static boolean isEnglish(JSONObject t) {
        if (t == null) return false;
        String lang = t.isNull("lang") ? "" : t.optString("lang").trim().toLowerCase(java.util.Locale.US);
        if (!lang.isEmpty())
            return lang.equals("en") || lang.equals("eng") || lang.equals("english") || lang.startsWith("en-")
                || lang.startsWith("en_");
        String label = t.optString("label").trim().toLowerCase(java.util.Locale.US);
        if (label.contains("english") || EN_WORD.matcher(label).find()) return true;
        return t.optString("key").startsWith("e") && (label.isEmpty() || label.equals("external"));
    }

    /**
     * Indices of the tracks the Subtitles sheet lists: English only. The track that is on now is
     * always listed so it can be seen and turned off. A title with no English track lists them all
     * (as the Roku channel does) rather than showing an empty sheet.
     */
    static java.util.List<Integer> menuTracks(JSONArray subs, String currentKey) {
        java.util.List<Integer> en = new java.util.ArrayList<>(), all = new java.util.ArrayList<>();
        String cur = normalizeKey(currentKey);
        boolean anyEnglish = false;
        for (int i = 0; subs != null && i < subs.length(); i++) {
            JSONObject t = subs.optJSONObject(i);
            if (t == null) continue;
            all.add(i);
            boolean e = isEnglish(t);
            anyEnglish |= e;
            if (e || (!cur.isEmpty() && cur.equals(t.optString("key")))) en.add(i);
        }
        return anyEnglish ? en : all;
    }

    static String langOf(JSONObject playback, String key) {
        String k = normalizeKey(key);
        if (k.isEmpty() || playback == null) return "";
        JSONArray subs = playback.optJSONArray("subtitles");
        for (int i = 0; subs != null && i < subs.length(); i++) {
            JSONObject s = subs.optJSONObject(i);
            if (s != null && k.equals(s.optString("key")) && !s.isNull("lang"))
                return s.optString("lang");
        }
        return "";
    }

    /**
     * Stream-index for {@code &burn=}, from keys like {@code s2}. 0 means "do not burn"
     * (Off, a text track, or a key with no digits).
     */
    static int burnIndex(String key) {
        String k = normalizeKey(key);
        if (k.isEmpty()) return 0;
        String digits = k.replaceAll("[^0-9]", "");
        if (digits.isEmpty()) return 0;
        try {
            return Integer.parseInt(digits);
        } catch (Exception e) {
            return 0;
        }
    }

    /**
     * @param firstTranscode the first transcode profile the device can use (for example {@code 1080p}
     *                       or {@code 2160p.hevc}), used only when turning a burned-in track on
     * @param streamBurned true when the current HLS/remux run was started with {@code &burn=},
     *                     so Off must start a new run even if the menu key was already cleared
     */
    static Decision decide(String currentKey, String newKey, String currentMode,
                           JSONObject playback, String firstTranscode) {
        return decide(currentKey, newKey, currentMode, playback, firstTranscode, false);
    }

    static Decision decide(String currentKey, String newKey, String currentMode,
                           JSONObject playback, String firstTranscode, boolean streamBurned) {
        String from = normalizeKey(currentKey);
        String to = normalizeKey(newKey);
        boolean wasBurn = isBurnTrack(playback, from) || streamBurned;
        boolean nowBurn = isBurnTrack(playback, to);
        if (!wasBurn && !nowBurn) {
            return new Decision(Action.APPLY_TEXT, to, currentMode, false);
        }
        String mode;
        if (nowBurn) {
            // Stay on the current transcode/remux tier when it can burn; remux cannot.
            if (QualityMenu.validMode(currentMode) && !"direct".equals(currentMode) && !"remux".equals(currentMode))
                mode = currentMode;
            else
                mode = QualityMenu.validMode(firstTranscode) ? firstTranscode : "1080p";
        } else {
            mode = modeAfterLeavingBurn(playback, currentMode, firstTranscode);
        }
        return new Decision(Action.RESTART, to, mode, nowBurn);
    }

    /**
     * 2.9.4: leave the viewer on the quality they were already watching. 2.9.3 always
     * jumped to direct play when the file allowed it, so Off only appeared to work there
     * and every remux/transcode tier kept the burned-in picture.
     */
    static String modeAfterLeavingBurn(JSONObject playback, String currentMode, String firstTranscode) {
        if (QualityMenu.validMode(currentMode)) return currentMode;
        if (playback != null && (playback.optBoolean("direct") || playback.optBoolean("direct_maybe")))
            return "direct";
        if (playback != null && playback.optBoolean("remux")) return "remux";
        return QualityMenu.validMode(firstTranscode) ? firstTranscode : "1080p";
    }
}
