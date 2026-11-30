package org.movinite.app;

/**
 * 2.8.5: accumulated ±10s feedback for double-tap (and skip buttons).
 * A second skip in the same direction within WINDOW_MS adds another 10 seconds.
 */
final class SkipCue {
    static final long WINDOW_MS = 1200L;
    static final int STEP_SEC = 10;

    int signedSeconds;
    long lastAt;

    /** direction is -1 (back) or +1 (forward). Returns the running signed total in seconds. */
    int accumulate(int direction, long nowMs) {
        if (direction == 0) return signedSeconds;
        int sign = direction < 0 ? -1 : 1;
        if (signedSeconds != 0 && Integer.signum(signedSeconds) == sign && nowMs - lastAt <= WINDOW_MS)
            signedSeconds += sign * STEP_SEC;
        else
            signedSeconds = sign * STEP_SEC;
        lastAt = nowMs;
        return signedSeconds;
    }

    void reset() { signedSeconds = 0; lastAt = 0; }

    static String label(int signedSeconds) {
        if (signedSeconds == 0) return "";
        String sign = signedSeconds > 0 ? "+" : "−";
        return sign + Math.abs(signedSeconds) + "s";
    }

    /** Max height for a bottom sheet so it stays below the top chrome. */
    static int sheetMaxHeight(int rootHeight, int topReserved, int bottomMargin) {
        if (rootHeight <= 0) return 0;
        return Math.max(0, rootHeight - Math.max(0, topReserved) - Math.max(0, bottomMargin));
    }
}
