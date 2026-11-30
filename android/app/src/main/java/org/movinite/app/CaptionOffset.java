package org.movinite.app;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 2.9.1: sidecar / extracted VTT cues use title time, but a mid-title HLS stream's player
 * clock starts at 0. Shift cue times by {@link StreamClock#baseMs()} so they line up
 * after a resume, a quality switch, or a seek that started a new stream.
 */
final class CaptionOffset {
    private CaptionOffset() {}

    private static final Pattern ARROW = Pattern.compile(
        "^((?:\\d{2}:)?\\d{2}:\\d{2}[.,]\\d{3})(\\s*-->\\s*)((?:\\d{2}:)?\\d{2}:\\d{2}[.,]\\d{3})(.*)$");
    private static final Pattern TS = Pattern.compile("(?:(\\d{2}):)?(\\d{2}):(\\d{2})[.,](\\d{3})");

    static long parseTs(String s) {
        if (s == null) return 0;
        Matcher m = TS.matcher(s.trim());
        if (!m.matches()) return 0;
        int hh = m.group(1) == null ? 0 : Integer.parseInt(m.group(1));
        return ((hh * 60L + Integer.parseInt(m.group(2))) * 60 + Integer.parseInt(m.group(3))) * 1000
            + Integer.parseInt(m.group(4));
    }

    static String formatTs(long ms) {
        if (ms < 0) ms = 0;
        long hh = ms / 3_600_000;
        long rem = ms % 3_600_000;
        long mm = rem / 60_000;
        rem %= 60_000;
        long ss = rem / 1000;
        long milli = rem % 1000;
        return String.format(java.util.Locale.US, "%02d:%02d:%02d.%03d", hh, mm, ss, milli);
    }

    /** Rewrite cue times so they match a stream that starts {@code offsetMs} into the title. */
    static String shiftVtt(String text, long offsetMs) {
        if (text == null || text.isEmpty() || offsetMs == 0) return text;
        String body = text.replace("\r\n", "\n").replace("\r", "\n");
        if (body.startsWith("\uFEFF")) body = body.substring(1);
        String[] blocks = body.trim().split("\n\n+");
        List<String> out = new ArrayList<>();
        for (String block : blocks) {
            String[] lines = block.split("\n", -1);
            int idx = -1;
            for (int i = 0; i < lines.length; i++) {
                if (ARROW.matcher(lines[i].trim()).matches()) { idx = i; break; }
            }
            if (idx < 0) { out.add(block); continue; }
            Matcher m = ARROW.matcher(lines[idx].trim());
            if (!m.matches()) { out.add(block); continue; }
            long start = parseTs(m.group(1)) - offsetMs;
            long end = parseTs(m.group(3)) - offsetMs;
            if (end <= 0) continue;
            if (start < 0) start = 0;
            lines[idx] = formatTs(start) + m.group(2) + formatTs(end) + m.group(4);
            out.add(String.join("\n", lines));
        }
        if (out.isEmpty()) return "";
        return String.join("\n\n", out) + "\n";
    }
}
