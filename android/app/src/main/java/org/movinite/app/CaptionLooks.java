package org.movinite.app;

import android.graphics.Color;
import android.graphics.Typeface;

import androidx.media3.ui.CaptionStyleCompat;
import androidx.media3.ui.SubtitleView;

/**
 * 2.8.4: native caption overlay is white text with a dark outline and no box
 * or window color, for both sidecar VTT and embedded text tracks.
 */
final class CaptionLooks {
    static final int TEXT = Color.WHITE;
    static final int BACKGROUND = Color.TRANSPARENT;
    static final int WINDOW = Color.TRANSPARENT;
    static final int EDGE = Color.BLACK;
    static final int EDGE_TYPE = CaptionStyleCompat.EDGE_TYPE_OUTLINE;

    private CaptionLooks() {}

    static CaptionStyleCompat overlayStyle() {
        return new CaptionStyleCompat(TEXT, BACKGROUND, WINDOW, EDGE_TYPE, EDGE, Typeface.DEFAULT_BOLD);
    }

    static void apply(SubtitleView view) {
        if (view == null) return;
        view.setStyle(overlayStyle());
        // Drop VTT / embedded cue colors so a sidecar or in-band track cannot paint a box.
        view.setApplyEmbeddedStyles(false);
        view.setApplyEmbeddedFontSizes(false);
    }
}
