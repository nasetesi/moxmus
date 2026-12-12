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

    static final int CREDITS_UP_NEXT = 0, CREDITS_END_TITLE = 1;

    private SkipControls() {}

    /**
     * 2.10.8: what Skip Credits does. With a next item it shows Up Next. Without one the title is over.
     * 2.10.9: the player ends the title where it stands; it no longer seeks to the end to get there.
     */
    static int creditsAction(boolean hasNext) {
        return hasNext ? CREDITS_UP_NEXT : CREDITS_END_TITLE;
    }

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
