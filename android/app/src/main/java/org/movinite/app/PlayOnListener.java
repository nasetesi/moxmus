package org.movinite.app;

import android.content.Context;
import android.os.Build;
import android.provider.Settings;

import java.net.HttpURLConnection;
import java.util.UUID;

/**
 * 2.10.0: the television half of "Play on TV". While MOXMUS is open on a television, one thread
 * keeps a long poll open to the server and hands any command to {@link App}. It stops when the
 * app leaves the screen, so a television on another app or switched off is not offered.
 */
final class PlayOnListener {
    interface Sink { void onCommand(PlayOn.Command c); }

    private static final String KEY_DEVICE = "play_on_device";

    /** What the native player is showing right now; set by PlayerActivity, read by the listen call. */
    static volatile PlayOn.Now now;

    private final Context app;
    private final Sink sink;
    private volatile int gen;
    private volatile HttpURLConnection open;
    private final Object sleeper = new Object();

    PlayOnListener(Context app, Sink sink) {
        this.app = app.getApplicationContext();
        this.sink = sink;
    }

    /** One id per install, made on first use. It names this device to the server and nothing else. */
    static String deviceId(Context c) {
        android.content.SharedPreferences sp = Prefs.sp(c);
        String id = sp.getString(KEY_DEVICE, null);
        if (id == null || id.isEmpty()) {
            id = UUID.randomUUID().toString();
            sp.edit().putString(KEY_DEVICE, id).apply();
        }
        return id;
    }

    /** The name the owner gave the device in Android's settings, or its model. */
    static String deviceName(Context c, String fallback) {
        String n = null;
        try { n = Settings.Global.getString(c.getContentResolver(), "device_name"); } catch (Exception ignored) { }
        if (n == null || n.trim().isEmpty()) n = Build.MODEL;
        return PlayOn.cleanName(n, fallback);
    }

    synchronized void start() {
        final int mine = ++gen;
        Thread t = new Thread(() -> loop(mine), "play-on-listen");
        t.setDaemon(true);
        t.start();
    }

    synchronized void stop() {
        gen++;
        final HttpURLConnection c = open;
        // disconnect() from another thread ends the blocked read; it must not run on the main thread.
        if (c != null) new Thread(c::disconnect, "play-on-stop").start();
        synchronized (sleeper) { sleeper.notifyAll(); }
    }

    private void loop(int mine) {
        final String device = deviceId(app);
        final String name = deviceName(app, "Android TV");
        int failures = 0;
        while (gen == mine) {
            int code = 0;
            String body = null;
            try {
                ServerApi api = new ServerApi(app);     // a new one each time: the sign-in may have changed
                if (!api.signedIn()) { sleep(15_000, mine); continue; }
                HttpURLConnection conn = api.open(PlayOn.LISTEN);
                open = conn;
                try {
                    conn.setReadTimeout(PlayOn.LISTEN_READ_MS);
                    conn.setRequestMethod("POST");
                    conn.setDoOutput(true);
                    conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                    byte[] raw = PlayOn.listenBody(device, name, "tv", BuildConfigInfo.VERSION, now)
                        .toString().getBytes("UTF-8");
                    try (java.io.OutputStream os = conn.getOutputStream()) { os.write(raw); }
                    code = conn.getResponseCode();
                    if (code == 200) {
                        java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
                        try (java.io.InputStream in = conn.getInputStream()) {
                            byte[] buf = new byte[4096];
                            int n;
                            while ((n = in.read(buf)) > 0 && bo.size() < 65536) bo.write(buf, 0, n);
                        }
                        body = bo.toString("UTF-8");
                    }
                } finally {
                    open = null;
                    conn.disconnect();
                }
            } catch (Exception e) {
                code = 0;
            }
            if (gen != mine) return;
            if (code == 200) {
                failures = 0;
                PlayOn.Command c = PlayOn.parseCommand(body);
                if (c != null) sink.onCommand(c);
                continue;
            }
            failures++;
            long wait = PlayOn.retryMs(code, failures);
            if (wait == PlayOn.STOP) return;
            sleep(wait, mine);
        }
    }

    private void sleep(long ms, int mine) {
        long until = System.currentTimeMillis() + ms;
        synchronized (sleeper) {
            while (gen == mine) {
                long left = until - System.currentTimeMillis();
                if (left <= 0) return;
                try { sleeper.wait(left); } catch (InterruptedException e) { return; }
            }
        }
    }

    /** Tell the server how a command went. Fire and forget, off the main thread. */
    static void ack(Context c, String id, boolean playing, String detail) {
        if (id == null || id.isEmpty()) return;
        final Context app = c.getApplicationContext();
        new Thread(() -> {
            try { new ServerApi(app).postJson(PlayOn.ACK, PlayOn.ackBody(id, playing, detail), 10_000); }
            catch (Exception ignored) { }
        }, "play-on-ack").start();
    }
}
