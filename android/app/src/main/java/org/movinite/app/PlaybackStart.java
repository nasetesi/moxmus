package org.movinite.app;

/**
 * 2.8.3: resume and Fill/caption helpers. The transcode HLS playlist already
 * begins at {@code start=}; seeking again double-offsets the playhead or
 * restarts ffmpeg (seen on Aladdin 1992 2K HEVC).
 */
final class PlaybackStart {
    private PlaybackStart() {}

    /** Saved progress under 30s starts at the beginning (matches loadAndPlay). */
    /**
     * 2.9.2: decide where a new PlayerActivity should begin.
     * {@code fromStart} is Play from start (always 0, even when there is saved progress).
     * Resume / an explicit start time use {@code requestedStart}.
     * Plain Play, or a missing start, uses saved progress when it is past 30 s.
     */
    static double resolveStart(boolean fromStart, double requestedStart, double savedPosition) {
        if (fromStart) return 0;
        if (requestedStart > 30) return requestedStart;
        if (requestedStart > 0) return requestedStart;
        if (savedPosition > 30) return savedPosition;
        return 0;
    }

    static int startSegment(double positionS, int segSeconds) {
        if (positionS <= 30 || segSeconds <= 0) return 0;
        return (int) Math.floor(positionS / segSeconds);
    }

    /**
     * Direct file playback may seek to the saved time on STATE_READY.
     * Transcode HLS must not: {@code &start=} already chose the first segment.
     */
    static boolean shouldSeekOnReady(boolean transcodeHls, double startAtS, double currentPosS) {
        if (transcodeHls) return false;
        return startAtS > 1 && Math.abs(currentPosS - startAtS) > 2;
    }

    /**
     * 2.10.2: whether to ask the server for a playlist of the whole title ({@code &full=1}, server 2.9.1+).
     * Not for shared titles (negative ids, or playback marked remote), and not again on a server that
     * already answered with a mid-title list.
     */
    static boolean askFullList(long itemId, boolean remote, boolean refusedBefore) {
        return itemId > 0 && !remote && !refusedBefore;
    }

    static boolean allowFillWhenBurnedIn() { return false; }

    static String fillWithBurnInMessage() {
        return "Captions are burned into the picture. Fit keeps them on screen.";
    }

    /**
     * Bottom padding for the overlay SubtitleView, which sits on the screen
     * (not inside the cropped video frame). When the chrome is up, sit above
     * the seek bar; otherwise clear the nav / gesture inset.
     */
    static int captionBottomPx(int navInsetPx, int chromeHeightPx, boolean chromeVisible, int minPx) {
        int inset = Math.max(0, navInsetPx);
        int chrome = chromeVisible ? Math.max(0, chromeHeightPx) : 0;
        return Math.max(Math.max(0, minPx), inset + chrome);
    }

    /**
     * HLS {@code player=} token. Play from start appends {@code -fs} so the server
     * opens a new transcode session instead of keeping a mid-title start=0 reload
     * on the existing one (2.8.4 {@code keeping start at N instead of 0}).
     * Resume / in-player quality changes without fromStart stay on {@code native-<ver>}.
     */
    static String playerToken(String version, boolean fromStart) {
        String v = version == null ? "" : version;
        return "native-" + v + (fromStart ? "-fs" : "");
    }

    /** {@code &start=} plus {@code &from_start=1} when the user chose Play from start. */
    static String hlsStartQuery(int startSeg, boolean fromStart) {
        String q = "&start=" + Math.max(0, startSeg);
        if (fromStart) q += "&from_start=1";
        return q;
    }
}
