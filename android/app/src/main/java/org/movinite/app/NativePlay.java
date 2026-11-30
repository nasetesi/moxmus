package org.movinite.app;

/**
 * 2.8.2: phones use the native ExoPlayer (4K / 2K HEVC is smooth on the device decoder).
 * Televisions keep the same native player as before. A phone can opt back into the in-page
 * web player from Account ("Use web player"), and a fatal ExoPlayer error also falls back.
 */
final class NativePlay {
    private NativePlay() {}

    /** True on television, and on phones unless the user chose the web player. */
    static boolean useNativePlayer(boolean television) {
        return useNativePlayer(television, false);
    }

    /**
     * @param useWebPlayerPref phone Account toggle. Ignored on television (TV UI is unchanged).
     */
    static boolean useNativePlayer(boolean television, boolean useWebPlayerPref) {
        if (television) return true;
        return !useWebPlayerPref;
    }

    /** A single tap on empty video (not a button or the seek bar) toggles the chrome. */
    static boolean tapTogglesChrome(boolean hitInteractive) {
        return !hitInteractive;
    }

    /**
     * Double-tap zones: left third rewinds, right third skips ahead, middle toggles chrome.
     * x is 0..width in the same units.
     */
    static final int TAP_TOGGLE = 0;
    static final int TAP_BACK = -1;
    static final int TAP_FWD = 1;

    static int doubleTapAction(float x, int width) {
        if (width <= 0) return TAP_TOGGLE;
        if (x < width / 3f) return TAP_BACK;
        if (x > width * 2f / 3f) return TAP_FWD;
        return TAP_TOGGLE;
    }

    /**
     * Pinch-to-zoom feedback for Fill / Fit, matching the web player.
     * Scale &gt; 1 is pinch out (Fill); scale &lt; 1 is pinch in (Fit).
     */
    static final class Pinch {
        final boolean apply;
        final boolean fillCrop;
        final String message;
        Pinch(boolean apply, boolean fillCrop, String message) {
            this.apply = apply;
            this.fillCrop = fillCrop;
            this.message = message;
        }
    }

    static Pinch pinch(float scaleFactor, boolean fillCrop, boolean alreadyFills) {
        if (scaleFactor > 1.08f) {
            if (fillCrop || alreadyFills) return new Pinch(false, true, "Already fills the screen");
            return new Pinch(true, true, "Fill");
        }
        if (scaleFactor < 0.92f) {
            if (!fillCrop) return new Pinch(false, false, null);
            return new Pinch(true, false, "Fit");
        }
        return new Pinch(false, fillCrop, null);
    }

    /**
     * True when the video aspect already matches the view, so Fit and Fill look the same.
     * Widths and heights must be in the same units; 0 means unknown.
     */
    static boolean alreadyFills(int videoW, int videoH, int viewW, int viewH) {
        if (videoW <= 0 || videoH <= 0 || viewW <= 0 || viewH <= 0) return false;
        float video = videoW / (float) videoH;
        float view = viewW / (float) viewH;
        return Math.abs(video - view) < 0.02f;
    }
}
