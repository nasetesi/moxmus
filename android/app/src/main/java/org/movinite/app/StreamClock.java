package org.movinite.app;

/**
 * 2.8.10: where the player's clock sits on the title's timeline.
 *
 * A transcode or remux HLS playlist that starts mid-title ({@code &start=N}) lists only the segments from N on, so
 * ExoPlayer's position and duration count from that first segment: 0 is the title time {@link #baseMs}, and the
 * duration is what is left. Direct play is the whole file, base 0. Reading ExoPlayer's position as the title time
 * made every quality switch after a resume restart near 0:00 (4K at 7:00, then 2K: start=0..15), and saved a
 * short progress for the title. Everything that means "title time" (switching, saving progress, the seek bar,
 * intro markers, skip) goes through this class.
 */
final class StreamClock {
    private boolean hls;
    private boolean full;
    private long baseMs;
    private long segMs;          // 2.10.3: segment length of a playhead list, 0 otherwise

    /** Whole-file playback (or no stream yet): player time is title time. */
    void startDirect() { hls = false; full = false; baseMs = 0; segMs = 0; }

    /**
     * 2.10.2: an HLS stream asked for with {@code &full=1} (server 2.9.1+). The playlist lists the whole title
     * from 0 while the server starts converting at the playhead, so player time is title time and a skip back
     * is an ordinary seek, not a new stream. If the server ignored the request, {@link #calibrate} finds the
     * real first segment and {@link #fullRefused()} says so.
     */
    void startHlsFull() { hls = true; full = true; baseMs = 0; segMs = 0; }

    /** True after {@link #calibrate} when a stream asked for as a full list turned out to start mid-title. */
    boolean fullRefused() { return full && baseMs > 0; }

    /** An HLS stream asked to start at {@code atS}; the playlist begins at the segment holding it. */
    void startHls(double atS, int segSeconds) {
        hls = true;
        full = false;
        segMs = Math.max(1, segSeconds) * 1000L;
        baseMs = (long) PlaybackStart.startSegment(atS, segSeconds) * Math.max(1, segSeconds) * 1000L;
    }

    /**
     * Once the playlist is loaded its length is exact: the playlist runs to the end of the title, so the
     * title time of its first segment is the item duration minus the playlist duration. This also covers a
     * keyframe-cut remux (uneven segments) and a server that began at another segment than asked.
     */
    void calibrate(long itemDurMs, long windowDurMs) {
        if (!hls || itemDurMs <= 0 || windowDurMs <= 0) return;
        long b = itemDurMs - windowDurMs;
        if (b < 1000) b = 0;                         // EXTINF rounding on a from-the-start playlist
        // A full list is the whole title; its length can differ a little from the stored duration. A server
        // that ignored full=1 starts at a segment past 30 s (PlaybackStart.startSegment), never inside it.
        if (full && b < 30_000) b = 0;
        if (b >= itemDurMs) return;
        baseMs = b;
    }

    boolean isHls() { return hls; }
    long baseMs() { return baseMs; }

    /** Title time for a player position. */
    long absMs(long playerPosMs) { return baseMs + Math.max(0, playerPosMs); }

    /** Title length: the item's own duration when known, else what the player can see. */
    long durMs(long itemDurMs, long windowDurMs) {
        if (itemDurMs > 0) return itemDurMs;
        return windowDurMs > 0 ? baseMs + windowDurMs : 0;
    }

    /** True when {@code absMs} lies before the first segment of this stream: it needs a new stream there. */
    boolean needsRestart(long absMs) { return hls && absMs < baseMs; }

    /** Segments behind the newest one loaded that a playhead list can still be asked for (the server keeps 40). */
    static final int KEPT_SEGMENTS = 30;

    /**
     * 2.10.3: the same, and also true for a playhead list (no {@code full=1}: shared titles) when the
     * target lies further behind the newest loaded part ({@code loadedAbsMs}) than the server keeps.
     * The list still names those segments but the files are gone. A new stream at the target is the
     * clean way back there.
     */
    boolean needsRestart(long absMs, long loadedAbsMs) {
        if (needsRestart(absMs)) return true;
        return hls && !full && segMs > 0 && loadedAbsMs - absMs > KEPT_SEGMENTS * segMs;
    }

    /** Player position for a title time inside this stream. */
    long toPlayerMs(long absMs) { return Math.max(0, absMs - baseMs); }
}
