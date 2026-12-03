package org.movinite.app;

import android.app.Activity;
import android.app.Application;
import android.content.Intent;
import android.content.res.Configuration;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.Toast;

/**
 * 2.10.0: keeps the "Play on TV" listener running while any screen of the app is showing on a
 * television, and opens the native player when a command arrives.
 */
public class App extends Application implements Application.ActivityLifecycleCallbacks {
    private final Handler main = new Handler(Looper.getMainLooper());
    private PlayOnListener listener;
    private int started;
    private Activity top;

    @Override
    public void onCreate() {
        super.onCreate();
        boolean tv = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_TYPE_MASK)
            == Configuration.UI_MODE_TYPE_TELEVISION;
        if (!tv) return;                       // phones send, they do not listen
        listener = new PlayOnListener(this, c -> main.post(() -> deliver(c)));
        registerActivityLifecycleCallbacks(this);
    }

    private void deliver(PlayOn.Command c) {
        Activity a = top;
        if (a == null || a.isFinishing() || started == 0) {
            PlayOnListener.ack(this, c.id, false, "MOXMUS is not open on the TV");
            return;
        }
        if (!c.isPlay()) {
            PlayOnListener.ack(this, c.id, false, PlayOn.UNSUPPORTED);
            return;
        }
        if (a instanceof LoginActivity || a instanceof SetupActivity || a instanceof OfflinePlayerActivity) {
            PlayOnListener.ack(this, c.id, false, "The TV is not ready to play");
            return;
        }
        Intent i = new Intent(a, PlayerActivity.class)
            .putExtra(PlayerActivity.EXTRA_ITEM, c.itemId)
            .putExtra(PlayerActivity.EXTRA_START, c.startS)
            .putExtra(PlayerActivity.EXTRA_FROM_START, c.fromStart)
            .putExtra(PlayerActivity.EXTRA_AUDIO, c.audio)
            .putExtra(PlayerActivity.EXTRA_SUB, c.sub)
            .putExtra(PlayerActivity.EXTRA_PLAY_ON, c.id);
        Toast.makeText(a, "Playing from " + c.from, Toast.LENGTH_SHORT).show();
        if (a instanceof PlayerActivity) {
            // Something is already playing: free its decoder first, and let the new player answer
            // to whoever opened the old one.
            ((PlayerActivity) a).replaceWith(i);
        } else if (a instanceof MainActivity) {
            a.startActivityForResult(i, MainActivity.REQ_NATIVE_PLAY);
        } else {
            a.startActivity(i);
        }
    }

    @Override public void onActivityStarted(Activity a) {
        top = a;
        if (++started == 1 && listener != null) listener.start();
    }
    @Override public void onActivityStopped(Activity a) {
        if (top == a) top = null;
        if (--started <= 0) {
            started = 0;
            if (listener != null) listener.stop();
        }
    }
    @Override public void onActivityResumed(Activity a) { top = a; }
    @Override public void onActivityCreated(Activity a, Bundle b) { }
    @Override public void onActivityPaused(Activity a) { }
    @Override public void onActivitySaveInstanceState(Activity a, Bundle b) { }
    @Override public void onActivityDestroyed(Activity a) { if (top == a) top = null; }
}
