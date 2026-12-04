package org.movinite.app;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

/**
 * 2.8.1: start a short-lived hand-off code on the server and open MOXMUS Settings
 * with the server URL and code. Pure helpers are unit-tested on the JVM.
 */
final class SettingsHandoff {
    static final String PREFS = "movinite_handoff";
    static final String KEY_DEVICE_ID = "device_id";
    static final String DEVICE_ID_COLUMN = "device_id";
    static final String DEVICE_ID_PERMISSION = "org.movinite.admin.READ_DEVICE_ID";

    private SettingsHandoff() {}

    /**
     * Authorities of the Settings app ContentProvider that holds its device_id
     * (2.7.6: the Settings app creates the id; the code only works from that id).
     */
    static String[] deviceIdAuthorities() {
        // The Settings provider authority is "${applicationId}.deviceid", so it follows the package list.
        String[] pkgs = SettingsApp.packages();
        String[] out = new String[pkgs.length];
        for (int i = 0; i < pkgs.length; i++) out[i] = pkgs[i] + ".deviceid";
        return out;
    }

    static String deviceIdUriString(String authority) {
        return "content://" + authority + "/id";
    }

    static android.net.Uri deviceIdUri(String authority) {
        return android.net.Uri.parse(deviceIdUriString(authority));
    }

    /** 2.7.6: 8-64 letters, digits, hyphen or underscore. */
    static boolean isDeviceId(String id) {
        return id != null && id.matches("[A-Za-z0-9_-]{8,64}");
    }

    /** Read a device_id from a query cursor (column {@link #DEVICE_ID_COLUMN}, else first column). */
    static String readDeviceId(String value) {
        return isDeviceId(value) ? value : null;
    }

    /**
     * The Settings app's stable device_id, or null if it is not installed or cannot be read.
     * Never invent one here: a start with the wrong id uses the code up.
     */
    static String settingsDeviceId(Context c) {
        if (c == null) return null;
        for (String auth : deviceIdAuthorities()) {
            android.database.Cursor cur = null;
            try {
                cur = c.getContentResolver().query(deviceIdUri(auth), null, null, null, null);
                if (cur != null && cur.moveToFirst()) {
                    int col = cur.getColumnIndex(DEVICE_ID_COLUMN);
                    String id = col >= 0 ? cur.getString(col) : cur.getString(0);
                    String ok = readDeviceId(id);
                    if (ok != null) return ok;
                }
            } catch (Exception ignored) {
            } finally {
                if (cur != null) cur.close();
            }
        }
        return null;
    }

    /** Legacy helper kept for tests: a lowercase hex id, 32 characters. */
    static String deviceId(Context c) {
        if (c == null) return "";
        String fromSettings = settingsDeviceId(c);
        if (fromSettings != null) return fromSettings;
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String id = p.getString(KEY_DEVICE_ID, "");
        if (id == null || id.isEmpty()) {
            id = newDeviceId();
            p.edit().putString(KEY_DEVICE_ID, id).apply();
        }
        return id;
    }

    /** A lowercase hex id, 32 characters. Valid as a 2.7.6 device_id. */
    static String newDeviceId() {
        byte[] b = new byte[16];
        new java.security.SecureRandom().nextBytes(b);
        return toHex(b);
    }

    static String toHex(byte[] b) {
        StringBuilder s = new StringBuilder(b.length * 2);
        for (byte v : b) s.append(String.format("%02x", v));
        return s.toString();
    }

    static JSONObject startBody(String deviceId) throws Exception {
        JSONObject o = new JSONObject();
        o.put("device_id", deviceId == null ? "" : deviceId);
        return o;
    }

    static String parseCode(JSONObject resp) {
        if (resp == null) return null;
        String code = resp.optString("code", "").trim();
        return code.isEmpty() ? null : code;
    }

    static int parseExpiresIn(JSONObject resp) {
        if (resp == null) return 0;
        return resp.optInt("expires_in", 0);
    }

    /**
     * Opens MOXMUS Settings. If the app is missing, returns false (caller shows the message).
     * For {@link SettingsApp#DEST_SETUP}, or when there is no session, only the server URL is passed.
     * Otherwise posts {@code /api/handoff/start} and includes the code when the server returns one.
     * A start failure still opens Settings so the user can sign in with a password.
     */
    static boolean launch(Activity a, String dest) {
        if (a == null || !SettingsApp.isInstalled(a)) return false;
        final String d = SettingsApp.normalizeDestination(dest);
        final String server = Prefs.serverUrl(a);
        if (SettingsApp.DEST_SETUP.equals(d) || server == null || server.isEmpty()) {
            return SettingsApp.open(a, d, server, null);
        }
        final ServerApi api = new ServerApi(a);
        if (!api.signedIn()) {
            return SettingsApp.open(a, d, server, null);
        }
        final String deviceId = settingsDeviceId(a);
        if (deviceId == null || deviceId.isEmpty()) {
            // Settings is installed but its id could not be read; password sign-in still works.
            return SettingsApp.open(a, d, server, null);
        }
        new Thread(() -> {
            String code = null;
            try {
                JSONObject r = api.postJson("/api/handoff/start", startBody(deviceId));
                code = parseCode(r);
            } catch (Exception ignored) {
                // 2.7.5 and older have no hand-off API; Settings falls back to a password.
            }
            final String c = code;
            a.runOnUiThread(() -> SettingsApp.open(a, d, server, c));
        }, "settings-handoff").start();
        return true;
    }
}
