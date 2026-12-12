package org.movinite.app;

/**
 * 2.10.9: where to reopen a stream that failed on a seek.
 *
 * A new stream at the seek target is what the viewer asked for. The exception is a target in the last
 * moments of the title: a stream opened there ends at once and the title is saved as watched (MS-117,
 * "Pressure": reopened at its last segment). Then the viewer goes back to where they were.
 */
final class SeekRecovery {
    private SeekRecovery() {}

    /** A seek target this close to the end reopens at the place the viewer came from. */
    static final long END_GUARD_MS = 30_000L;

    static double reopenAtS(long fromMs, long toMs, long durMs) {
        long from = Math.max(0L, fromMs);
        if (toMs < 0) return from / 1000.0;
        boolean atEnd = durMs > 0 && toMs >= durMs - END_GUARD_MS;
        return (atEnd ? from : toMs) / 1000.0;
    }
}
