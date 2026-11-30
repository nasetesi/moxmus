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

    private SkipControls() {}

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
