package org.movinite.app;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class NativePlayTest {
    @Test public void phonesUseTheNativePlayerByDefault() {
        assertTrue(NativePlay.useNativePlayer(false));
        assertTrue(NativePlay.useNativePlayer(false, false));
    }

    @Test public void phoneCanOptIntoTheWebPlayer() {
        assertFalse(NativePlay.useNativePlayer(false, true));
    }

    @Test public void televisionStaysOnTheNativePlayer() {
        assertTrue(NativePlay.useNativePlayer(true));
        assertTrue(NativePlay.useNativePlayer(true, true));
        assertTrue(NativePlay.useNativePlayer(true, false));
    }

    @Test public void tapOnEmptyVideoTogglesChrome() {
        assertTrue(NativePlay.tapTogglesChrome(false));
        assertFalse(NativePlay.tapTogglesChrome(true));
    }

    @Test public void doubleTapSeeksOnTheSides() {
        assertEquals(NativePlay.TAP_BACK, NativePlay.doubleTapAction(10, 900));
        assertEquals(NativePlay.TAP_TOGGLE, NativePlay.doubleTapAction(450, 900));
        assertEquals(NativePlay.TAP_FWD, NativePlay.doubleTapAction(890, 900));
    }

    @Test public void pinchFillFitAndAlreadyFills() {
        NativePlay.Pinch fill = NativePlay.pinch(1.2f, false, false);
        assertTrue(fill.apply);
        assertTrue(fill.fillCrop);
        assertEquals("Fill", fill.message);

        NativePlay.Pinch already = NativePlay.pinch(1.2f, false, true);
        assertFalse(already.apply);
        assertEquals("Already fills the screen", already.message);

        NativePlay.Pinch alreadyOn = NativePlay.pinch(1.3f, true, false);
        assertFalse(alreadyOn.apply);
        assertEquals("Already fills the screen", alreadyOn.message);

        NativePlay.Pinch fit = NativePlay.pinch(0.8f, true, false);
        assertTrue(fit.apply);
        assertFalse(fit.fillCrop);
        assertEquals("Fit", fit.message);

        NativePlay.Pinch alreadyFit = NativePlay.pinch(0.8f, false, false);
        assertFalse(alreadyFit.apply);
        assertNull(alreadyFit.message);
    }

    @Test public void alreadyFillsWhenAspectMatches() {
        assertTrue(NativePlay.alreadyFills(1920, 1080, 1920, 1080));
        assertTrue(NativePlay.alreadyFills(3840, 2160, 1920, 1080));
        assertFalse(NativePlay.alreadyFills(1920, 800, 1920, 1080));
        assertFalse(NativePlay.alreadyFills(0, 1080, 1920, 1080));
    }
}
