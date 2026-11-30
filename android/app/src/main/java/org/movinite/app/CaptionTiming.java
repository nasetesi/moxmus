package org.movinite.app;

import java.util.Locale;

/**
 * 2.9.2: a per-title caption delay, applied on top of {@link StreamClock} so the
 * user can nudge a sidecar that is a little early or late, and so a mid-title
 * stream still stays lined up.
 */
final class CaptionTiming {
    static final long MIN_MS = -30_000;
    static final long MAX_MS = 30_000;
    static final long STEP_FINE_MS = 100;
    static final long STEP_COARSE_MS = 1_000;

    private long delayMs;

    static long clamp(long ms) {
        return Math.max(MIN_MS, Math.min(MAX_MS, ms));
    }

    synchronized void setDelayMs(long ms) { delayMs = clamp(ms); }

    synchronized long delayMs() { return delayMs; }

    /** Add {@code deltaMs} and return the new delay. */
    synchronized long bump(long deltaMs) {
        delayMs = clamp(delayMs + deltaMs);
        return delayMs;
    }

    /**
     * Cue times are title time. Subtract this many milliseconds so they match a
     * stream that starts at {@code baseMs}, then add the user's delay (a positive
     * delay makes captions appear later).
     */
    synchronized long shiftMs(long baseMs) { return baseMs - delayMs; }

    static String label(long ms) {
        if (ms == 0) return "0.0 s";
        return String.format(Locale.US, "%+.1f s", ms / 1000.0);
    }
}
