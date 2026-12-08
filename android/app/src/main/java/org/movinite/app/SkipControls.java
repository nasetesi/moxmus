package org.movinite.app;

/**
 * 2.8.7: left skip is rewind (−10s, counter-clockwise arrow), right is forward (+10s).
 * These directions are in time, not start/end, so icons must not auto-mirror in RTL.
 */
final class SkipControls {
    static final long LEFT_MS = -10_000L;
    static final long RIGHT_MS = 10_000L;
    /** Unique mark in {@code ic_skip_back}: Material rewind tip points left. */
    static final String REWIND_TIP = "L7,6";
    /** Unique mark in {@code ic_skip_fwd}: Material forward tip points right. */
    static final String FORWARD_TIP = "L17,6";

    /** 2.10.8: Skip Credits with no next item parks this far before the end, like the web player. */
    static final long END_GAP_MS = 400L;
    static final int CREDITS_UP_NEXT = 0, CREDITS_SEEK_END = 1, CREDITS_FINISH = 2;

    private SkipControls() {}

    /**
     * 2.10.8: what Skip Credits does. With a next item it shows Up Next. Without one it seeks to the end
     * (the title then finishes by itself); when the length is unknown it finishes the player.
     */
    static int creditsAction(boolean hasNext, long durMs) {
        if (hasNext) return CREDITS_UP_NEXT;
        return durMs > END_GAP_MS ? CREDITS_SEEK_END : CREDITS_FINISH;
    }

    /** Where Skip Credits seeks to when there is no next item. */
    static long endSeekMs(long durMs) { return Math.max(0L, durMs - END_GAP_MS); }

    static long seekMs(boolean left) { return left ? LEFT_MS : RIGHT_MS; }

    static boolean isRewindArrow(String pathData) {
        return pathData != null && pathData.contains(REWIND_TIP) && !pathData.contains(FORWARD_TIP);
    }

    static boolean isForwardArrow(String pathData) {
        return pathData != null && pathData.contains(FORWARD_TIP) && !pathData.contains(REWIND_TIP);
    }

    static boolean autoMirrored(String vectorXml) {
        if (vectorXml == null) return false;
        return vectorXml.contains("android:autoMirrored=\"true\"");
    }
}
