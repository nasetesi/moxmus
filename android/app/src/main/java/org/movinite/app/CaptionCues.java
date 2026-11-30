package org.movinite.app;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 2.9.6: text captions are drawn by the app, not by ExoPlayer's text renderer.
 *
 * Until 2.9.5 every text track was a sidecar on the MediaItem, with cue times rewritten to the
 * stream's own clock. That had three ways to show nothing: a track picked while captions were Off
 * was never attached (Off attached no sidecars and the pick did not rebuild the item); the server
 * answers 202 with an empty WebVTT while it is still extracting an embedded track, and ExoPlayer
 * kept that empty file for the whole session; and two tracks in one language could not be told
 * apart by the track selector. Here the cues stay in title time and the player asks
 * {@link #textAt(long)} for the current title position, so a quality switch, a seek or a timing
 * nudge never has to restart the video.
 */
final class CaptionCues {
    static final class Entry {
        final long startMs, endMs;
        final String text;
        Entry(long startMs, long endMs, String text) {
            this.startMs = startMs;
            this.endMs = endMs;
            this.text = text;
        }
    }

    private static final Pattern ARROW = Pattern.compile(
        "^\\s*((?:\\d+:)?\\d{1,2}:\\d{2}[.,]\\d{1,3})\\s*-->\\s*((?:\\d+:)?\\d{1,2}:\\d{2}[.,]\\d{1,3})(?:\\s.*)?$");
    private static final Pattern TS = Pattern.compile("(?:(\\d+):)?(\\d{1,2}):(\\d{2})[.,](\\d{1,3})");
    private static final Pattern TAG = Pattern.compile("<[^>]*>");
    private static final Pattern ASS = Pattern.compile("\\{\\\\[^}]*\\}");

    private final List<Entry> entries;
    private final long maxDurMs;

    private CaptionCues(List<Entry> entries) {
        this.entries = entries;
        long max = 0;
        for (Entry e : entries) max = Math.max(max, e.endMs - e.startMs);
        this.maxDurMs = max;
    }

    int size() { return entries.size(); }
    boolean isEmpty() { return entries.isEmpty(); }
    List<Entry> entries() { return Collections.unmodifiableList(entries); }

    static long parseTs(String s) {
        if (s == null) return -1;
        Matcher m = TS.matcher(s.trim());
        if (!m.matches()) return -1;
        long hh = m.group(1) == null ? 0 : Long.parseLong(m.group(1));
        String frac = m.group(4);
        while (frac.length() < 3) frac += "0";
        return ((hh * 60 + Long.parseLong(m.group(2))) * 60 + Long.parseLong(m.group(3))) * 1000
            + Long.parseLong(frac);
    }

    /** Plain text for the overlay: no markup, no positioning overrides, no empty lines. */
    static String clean(String raw) {
        if (raw == null) return "";
        String t = TAG.matcher(raw).replaceAll("");
        t = ASS.matcher(t).replaceAll("");
        t = t.replace("&nbsp;", " ").replace("&lrm;", "").replace("&rlm;", "")
            .replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&");
        StringBuilder out = new StringBuilder();
        for (String line : t.split("\n")) {
            String l = line.trim();
            if (l.isEmpty()) continue;
            if (out.length() > 0) out.append('\n');
            out.append(l);
        }
        return out.toString();
    }

    /** Reads WebVTT (and SRT-style timestamps). Never throws; an unreadable file is an empty list. */
    static CaptionCues parse(String text) {
        List<Entry> out = new ArrayList<>();
        if (text == null || text.isEmpty()) return new CaptionCues(out);
        String body = text.replace("\r\n", "\n").replace('\r', '\n');
        if (body.startsWith("﻿")) body = body.substring(1);
        String[] lines = body.split("\n", -1);
        int i = 0;
        while (i < lines.length) {
            Matcher m = ARROW.matcher(lines[i]);
            if (!m.matches()) { i++; continue; }
            long start = parseTs(m.group(1));
            long end = parseTs(m.group(2));
            i++;
            StringBuilder cue = new StringBuilder();
            while (i < lines.length && !lines[i].trim().isEmpty()) {
                // A file with no blank line between cues: stop at the next timing line.
                if (ARROW.matcher(lines[i]).matches()) break;
                // ...or at that cue's number, the line just before it.
                if (i + 1 < lines.length && lines[i].trim().matches("\\d+")
                    && ARROW.matcher(lines[i + 1]).matches()) break;
                if (cue.length() > 0) cue.append('\n');
                cue.append(lines[i]);
                i++;
            }
            String shown = clean(cue.toString());
            if (start < 0 || end <= start || shown.isEmpty()) continue;
            out.add(new Entry(start, end, shown));
        }
        Collections.sort(out, (a, b) -> Long.compare(a.startMs, b.startMs));
        return new CaptionCues(out);
    }

    /** The caption text at a title time, or "" when nothing is spoken. Overlapping cues stack. */
    String textAt(long titleMs) {
        if (entries.isEmpty()) return "";
        int lo = 0, hi = entries.size() - 1, last = -1;
        while (lo <= hi) {
            int mid = (lo + hi) >>> 1;
            if (entries.get(mid).startMs <= titleMs) { last = mid; lo = mid + 1; }
            else hi = mid - 1;
        }
        if (last < 0) return "";
        int first = last;
        while (first > 0 && entries.get(first - 1).startMs >= titleMs - maxDurMs) first--;
        StringBuilder sb = null;
        for (int k = first; k <= last; k++) {
            Entry e = entries.get(k);
            if (titleMs < e.startMs || titleMs >= e.endMs) continue;
            if (sb == null) sb = new StringBuilder();
            else sb.append('\n');
            sb.append(e.text);
        }
        return sb == null ? "" : sb.toString();
    }
}
