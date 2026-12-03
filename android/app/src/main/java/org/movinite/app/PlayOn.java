package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * 2.10.0: "Play on TV". A phone picks one of the account's televisions that has MOXMUS open and
 * that television opens the title in its own native player at the phone's position. The server
 * only carries the small command (see MS-103 in the plan): the television long-polls
 * /api/play-on/listen, the phone posts to /api/play-on/send and watches /api/play-on/status.
 *
 * This class is the pure part: request bodies, answer parsing and the retry timing.
 */
final class PlayOn {
    private PlayOn() {}

    static final String LISTEN = "/api/play-on/listen";
    static final String ACK = "/api/play-on/ack";
    static final String TARGETS = "/api/play-on/targets";
    static final String SEND = "/api/play-on/send";
    static final String STATUS = "/api/play-on/status";

    /** How long one listen call may stay open on the server. Cloudflare allows far more. */
    static final int WAIT_S = 25;
    /** The read timeout of that call: the wait plus slack for a slow answer. */
    static final int LISTEN_READ_MS = (WAIT_S + 12) * 1000;
    /** How long the phone waits for the television to say it is playing. */
    static final int CONFIRM_S = 40;

    static final String ACTION_PLAY = "play";
    static final String NO_TV = "No TV found. Open MOXMUS on the TV first.";
    static final String OLD_SERVER = "This server does not have Play on TV yet";
    static final String UNSUPPORTED = "Not supported by this app version";

    static final long STOP = -1;

    /** What the television is doing, sent with every listen call. Null position means nothing is playing. */
    static final class Now {
        final long itemId;
        final double positionS;
        final boolean paused;
        Now(long itemId, double positionS, boolean paused) {
            this.itemId = itemId;
            this.positionS = positionS;
            this.paused = paused;
        }
    }

    static final class Command {
        final String id, action, sub, from;
        final long itemId;
        final double startS;
        final boolean fromStart;
        final int audio;
        Command(String id, String action, long itemId, double startS, boolean fromStart, int audio, String sub, String from) {
            this.id = id;
            this.action = action;
            this.itemId = itemId;
            this.startS = startS;
            this.fromStart = fromStart;
            this.audio = audio;
            this.sub = sub;
            this.from = from;
        }
        boolean isPlay() { return ACTION_PLAY.equals(action) && itemId > 0; }
    }

    static final class Target {
        final String device, name, kind;
        Target(String device, String name, String kind) {
            this.device = device;
            this.name = name;
            this.kind = kind;
        }
    }

    /** A name fit for a menu row: one line, no control characters, at most 40 characters. */
    static String cleanName(String raw, String fallback) {
        String s = raw == null ? "" : raw.replaceAll("[\\p{Cntrl}]+", " ").trim().replaceAll("\\s+", " ");
        if (s.isEmpty()) return fallback;
        return s.length() > 40 ? s.substring(0, 40).trim() : s;
    }

    static JSONObject listenBody(String device, String name, String kind, String appVersion, Now now) {
        JSONObject b = new JSONObject();
        try {
            b.put("device", device);
            b.put("name", name);
            b.put("kind", kind);
            b.put("app_version", appVersion);
            b.put("wait_s", WAIT_S);
            if (now == null || now.itemId <= 0) {
                b.put("playing", JSONObject.NULL);
            } else {
                JSONObject p = new JSONObject();
                p.put("item_id", now.itemId);
                p.put("position_s", Math.max(0, now.positionS));
                p.put("paused", now.paused);
                b.put("playing", p);
            }
        } catch (Exception ignored) { }
        return b;
    }

    /** The command in a listen answer, or null when there is none or it cannot be used at all. */
    static Command parseCommand(String json) {
        try {
            JSONObject o = new JSONObject(json == null || json.isEmpty() ? "{}" : json);
            JSONObject c = o.optJSONObject("command");
            if (c == null) return null;
            String id = c.optString("id", "");
            if (id.isEmpty()) return null;
            double start = c.optDouble("start_s", 0);
            if (Double.isNaN(start) || Double.isInfinite(start) || start < 0) start = 0;
            return new Command(id, c.optString("action", ""), c.optLong("item_id", 0), start,
                c.optBoolean("from_start", start <= 0), Math.max(0, c.optInt("audio", 0)),
                c.optString("sub", ""), cleanName(c.optString("from", ""), "another device"));
        } catch (Exception e) {
            return null;
        }
    }

    /** Online devices from a targets answer, without this device. Never throws. */
    static List<Target> parseTargets(String json, String self) {
        List<Target> out = new ArrayList<>();
        try {
            JSONObject o = new JSONObject(json == null || json.isEmpty() ? "{}" : json);
            JSONArray arr = o.optJSONArray("targets");
            for (int i = 0; arr != null && i < arr.length(); i++) {
                JSONObject t = arr.optJSONObject(i);
                if (t == null) continue;
                String device = t.optString("device", "");
                if (device.isEmpty() || device.equals(self)) continue;
                if (!t.optBoolean("online", true)) continue;
                out.add(new Target(device, cleanName(t.optString("name", ""), "TV"), t.optString("kind", "tv")));
            }
        } catch (Exception ignored) { }
        return out;
    }

    static JSONObject sendBody(String target, long itemId, double startS, int audio, String sub, String from) {
        JSONObject b = new JSONObject();
        try {
            b.put("target", target);
            b.put("action", ACTION_PLAY);
            b.put("item_id", itemId);
            b.put("start_s", Math.max(0, startS));
            b.put("from_start", startS <= 0);
            b.put("audio", Math.max(0, audio));
            b.put("sub", sub == null ? "" : sub);
            b.put("from", from);
        } catch (Exception ignored) { }
        return b;
    }

    static JSONObject ackBody(String id, boolean playing, String detail) {
        JSONObject b = new JSONObject();
        try {
            b.put("id", id);
            b.put("state", playing ? "playing" : "failed");
            String d = detail == null ? "" : detail;
            b.put("detail", d.length() > 200 ? d.substring(0, 200) : d);
        } catch (Exception ignored) { }
        return b;
    }

    static final int PENDING = 0, PLAYING = 1, FAILED = 2;

    /** Where a sent command stands: still on its way, playing on the television, or not going to play. */
    static int outcome(String statusJson) {
        try {
            String s = new JSONObject(statusJson == null || statusJson.isEmpty() ? "{}" : statusJson).optString("state", "");
            if ("playing".equals(s)) return PLAYING;
            if ("failed".equals(s) || "expired".equals(s)) return FAILED;
        } catch (Exception ignored) { }
        return PENDING;
    }

    static String failText(String statusJson, String tvName) {
        try {
            JSONObject o = new JSONObject(statusJson == null || statusJson.isEmpty() ? "{}" : statusJson);
            String d = o.optString("detail", "").trim();
            if (!d.isEmpty()) return tvName + ": " + d;
        } catch (Exception ignored) { }
        return tvName + " did not start it";
    }

    /**
     * How long the television waits before the next listen call after one that did not work.
     * {@link #STOP} means stop until the app is opened again (signed out). An old server without
     * the call is asked again every ten minutes; anything else backs off from 2 s to a minute.
     */
    static long retryMs(int httpCode, int failuresInARow) {
        if (httpCode == 401 || httpCode == 403) return STOP;
        if (httpCode == 404 || httpCode == 405) return 10 * 60_000L;
        int n = Math.max(1, Math.min(failuresInARow, 6));
        return Math.min(60_000L, 1000L << n);
    }
}
