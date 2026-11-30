package org.movinite.app;

import android.view.KeyEvent;

/**
 * 2.9.0: D-pad and remote keys for the television player chrome.
 * Phone layouts still use the same PlayerActivity; this only decides the action.
 */
final class TvRemote {
    enum Action {
        NONE,
        BACK_MENU,
        BACK_UPNEXT,
        BACK_HIDE_CHROME,
        BACK_EXIT,
        TOGGLE_PLAY_SHOW,
        PLAY,
        PAUSE,
        SKIP_BACK,
        SKIP_FWD,
        SHOW_CHROME
    }

    private TvRemote() {}

    static Action action(int key, boolean menuOpen, boolean chromeOn, boolean seekFocused,
                         boolean upNextVisible, boolean introVisible, boolean creditsVisible) {
        if (key == KeyEvent.KEYCODE_BACK || key == KeyEvent.KEYCODE_ESCAPE) {
            if (menuOpen) return Action.BACK_MENU;
            if (upNextVisible) return Action.BACK_UPNEXT;
            if (chromeOn) return Action.BACK_HIDE_CHROME;
            return Action.BACK_EXIT;
        }
        if (key == KeyEvent.KEYCODE_MEDIA_PLAY) return Action.PLAY;
        if (key == KeyEvent.KEYCODE_MEDIA_PAUSE) return Action.PAUSE;
        if (key == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE) return Action.TOGGLE_PLAY_SHOW;
        if (key == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD || key == KeyEvent.KEYCODE_MEDIA_SKIP_FORWARD)
            return menuOpen ? Action.NONE : Action.SKIP_FWD;
        if (key == KeyEvent.KEYCODE_MEDIA_REWIND || key == KeyEvent.KEYCODE_MEDIA_SKIP_BACKWARD)
            return menuOpen ? Action.NONE : Action.SKIP_BACK;

        if (isCenter(key)) {
            if (!chromeOn && !upNextVisible && !introVisible && !creditsVisible)
                return Action.TOGGLE_PLAY_SHOW;
            return Action.NONE;
        }
        if (key == KeyEvent.KEYCODE_DPAD_LEFT) {
            if (menuOpen) return Action.NONE;
            if (!chromeOn || seekFocused) return Action.SKIP_BACK;
            return Action.NONE;
        }
        if (key == KeyEvent.KEYCODE_DPAD_RIGHT) {
            if (menuOpen) return Action.NONE;
            if (!chromeOn || seekFocused) return Action.SKIP_FWD;
            return Action.NONE;
        }
        if (!chromeOn && !menuOpen && (key == KeyEvent.KEYCODE_DPAD_UP || key == KeyEvent.KEYCODE_DPAD_DOWN))
            return Action.SHOW_CHROME;
        return Action.NONE;
    }

    static boolean isCenter(int key) {
        return key == KeyEvent.KEYCODE_DPAD_CENTER
            || key == KeyEvent.KEYCODE_ENTER
            || key == KeyEvent.KEYCODE_NUMPAD_ENTER;
    }

    /** Settings sheet on television does not offer "Use web player"; the TV stays on the native player. */
    static boolean showWebPlayerRow(boolean television) {
        return !television;
    }
}
