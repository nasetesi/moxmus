package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import android.graphics.Color;

import androidx.media3.ui.CaptionStyleCompat;

import org.junit.Test;

public class CaptionLooksTest {
    @Test public void overlayHasWhiteTextTransparentBoxAndDarkOutline() {
        assertEquals(Color.WHITE, CaptionLooks.TEXT);
        assertEquals(Color.TRANSPARENT, CaptionLooks.BACKGROUND);
        assertEquals(Color.TRANSPARENT, CaptionLooks.WINDOW);
        assertEquals(Color.BLACK, CaptionLooks.EDGE);
        assertEquals(CaptionStyleCompat.EDGE_TYPE_OUTLINE, CaptionLooks.EDGE_TYPE);
        CaptionStyleCompat style = CaptionLooks.overlayStyle();
        assertEquals(Color.WHITE, style.foregroundColor);
        assertEquals(Color.TRANSPARENT, style.backgroundColor);
        assertEquals(Color.TRANSPARENT, style.windowColor);
        assertEquals(CaptionStyleCompat.EDGE_TYPE_OUTLINE, style.edgeType);
        assertEquals(Color.BLACK, style.edgeColor);
        assertTrue(Color.alpha(style.backgroundColor) == 0);
        assertTrue(Color.alpha(style.windowColor) == 0);
    }
}
