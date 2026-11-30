package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.view.KeyEvent;

import org.junit.Test;

public class TvRemoteTest {
    private static TvRemote.Action act(int key, boolean menu, boolean chrome, boolean seek,
                                      boolean upNext, boolean intro, boolean credits) {
        return TvRemote.action(key, menu, chrome, seek, upNext, intro, credits);
    }

    @Test public void backClosesSheetThenChromeThenExits() {
        assertEquals(TvRemote.Action.BACK_MENU, act(KeyEvent.KEYCODE_BACK, true, true, false, false, false, false));
        assertEquals(TvRemote.Action.BACK_UPNEXT, act(KeyEvent.KEYCODE_BACK, false, true, false, true, false, false));
        assertEquals(TvRemote.Action.BACK_HIDE_CHROME, act(KeyEvent.KEYCODE_BACK, false, true, false, false, false, false));
        assertEquals(TvRemote.Action.BACK_EXIT, act(KeyEvent.KEYCODE_BACK, false, false, false, false, false, false));
    }

    @Test public void centerWhenHiddenTogglesPlayAndShowsChrome() {
        assertEquals(TvRemote.Action.TOGGLE_PLAY_SHOW,
            act(KeyEvent.KEYCODE_DPAD_CENTER, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.TOGGLE_PLAY_SHOW,
            act(KeyEvent.KEYCODE_ENTER, false, false, false, false, false, false));
        // When chrome is up, Center activates the focused control instead.
        assertEquals(TvRemote.Action.NONE,
            act(KeyEvent.KEYCODE_DPAD_CENTER, false, true, false, false, false, false));
    }

    @Test public void playPauseKeyAlwaysToggles() {
        assertEquals(TvRemote.Action.TOGGLE_PLAY_SHOW,
            act(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, false, true, false, false, false, false));
        assertEquals(TvRemote.Action.PLAY, act(KeyEvent.KEYCODE_MEDIA_PLAY, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.PAUSE, act(KeyEvent.KEYCODE_MEDIA_PAUSE, false, true, false, false, false, false));
    }

    @Test public void dpadLeftRightSkipOnSeekOrWhenChromeHidden() {
        assertEquals(TvRemote.Action.SKIP_BACK, act(KeyEvent.KEYCODE_DPAD_LEFT, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.SKIP_FWD, act(KeyEvent.KEYCODE_DPAD_RIGHT, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.SKIP_BACK, act(KeyEvent.KEYCODE_DPAD_LEFT, false, true, true, false, false, false));
        assertEquals(TvRemote.Action.SKIP_FWD, act(KeyEvent.KEYCODE_DPAD_RIGHT, false, true, true, false, false, false));
        // Chrome visible, focus not on the seek bar: move focus, don't skip.
        assertEquals(TvRemote.Action.NONE, act(KeyEvent.KEYCODE_DPAD_LEFT, false, true, false, false, false, false));
        assertEquals(TvRemote.Action.NONE, act(KeyEvent.KEYCODE_DPAD_RIGHT, false, true, false, false, false, false));
        // A sheet is open: left/right stay in the sheet.
        assertEquals(TvRemote.Action.NONE, act(KeyEvent.KEYCODE_DPAD_LEFT, true, true, false, false, false, false));
    }

    @Test public void dpadUpDownShowChromeWhenHidden() {
        assertEquals(TvRemote.Action.SHOW_CHROME, act(KeyEvent.KEYCODE_DPAD_UP, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.SHOW_CHROME, act(KeyEvent.KEYCODE_DPAD_DOWN, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.NONE, act(KeyEvent.KEYCODE_DPAD_UP, false, true, false, false, false, false));
    }

    @Test public void mediaSkipKeysMatchTenSeconds() {
        assertEquals(TvRemote.Action.SKIP_FWD, act(KeyEvent.KEYCODE_MEDIA_FAST_FORWARD, false, false, false, false, false, false));
        assertEquals(TvRemote.Action.SKIP_BACK, act(KeyEvent.KEYCODE_MEDIA_REWIND, false, true, false, false, false, false));
        assertEquals(SkipControls.LEFT_MS, -10_000);
        assertEquals(SkipControls.RIGHT_MS, 10_000);
    }

    @Test public void webPlayerRowIsPhoneOnly() {
        assertTrue(TvRemote.showWebPlayerRow(false));
        assertFalse(TvRemote.showWebPlayerRow(true));
    }

    @Test public void skipCueAccumulatesOnRepeatedDpad() {
        SkipCue cue = new SkipCue();
        assertEquals(-10, cue.accumulate(-1, 1000));
        assertEquals(-20, cue.accumulate(-1, 1500));
        assertEquals(-30, cue.accumulate(-1, 2000));
        assertEquals(10, cue.accumulate(1, 4000));
        assertEquals(SkipCue.label(-20), "−20s");
    }
}
