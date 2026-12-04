package org.movinite.app;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;

/**
 * 2.8.0: hand-off hook for the future MOXMUS Settings app (a separate package).
 * The settings app is not shipped in this release; {@link #isInstalled} is false
 * until that APK is installed beside the player. Destinations and the intent
 * contract are fixed here so the settings app can honour them later.
 *
 * Intent: action {@link #ACTION}, extras {@link #EXTRA_DESTINATION} (see DEST_*),
 * {@link #EXTRA_SERVER} and {@link #EXTRA_CODE} (2.8.1 hand-off).
 * Packages tried, in order: {@link #PACKAGE_PRIVATE} (private signed builds),
 * {@link #PACKAGE_PUBLIC_MOXMUS} (public MOXMUS Settings, 2.10.4),
 * {@link #PACKAGE_PUBLIC} (older public source).
 */
final class SettingsApp {
    static final String PACKAGE_PRIVATE = "com.tukuia.movinite.admin";
    static final String PACKAGE_PUBLIC = "org.movinite.admin";
    /** 2.10.4: the public MOXMUS Settings build (Settings 1.0.6 and later). */
    static final String PACKAGE_PUBLIC_MOXMUS = "org.moxmus.admin";
    static final String ACTION = "org.movinite.admin.OPEN";
    static final String EXTRA_DESTINATION = "destination";
    /** 2.8.1: base URL of the server the player is signed in to (no trailing path). */
    static final String EXTRA_SERVER = "server";
    /** 2.8.1: one-time hand-off code from POST /api/handoff/start. */
    static final String EXTRA_CODE = "code";

    static final String DEST_HOME = "home";
    static final String DEST_SETUP = "setup";
    static final String DEST_SHARE = "share";
    static final String DEST_ACCOUNT = "account";

    private SettingsApp() {}

    static String[] packages() {
        return new String[] { PACKAGE_PRIVATE, PACKAGE_PUBLIC_MOXMUS, PACKAGE_PUBLIC };
    }

    /** Known destinations only; anything else becomes {@link #DEST_HOME}. */
    static String normalizeDestination(String dest) {
        if (dest == null) return DEST_HOME;
        switch (dest.trim().toLowerCase()) {
            case DEST_SETUP:
            case DEST_SHARE:
            case DEST_ACCOUNT:
            case DEST_HOME:
                return dest.trim().toLowerCase();
            default:
                return DEST_HOME;
        }
    }

    static String installedPackage(Context c) {
        if (c == null) return null;
        PackageManager pm = c.getPackageManager();
        for (String pkg : packages()) {
            try {
                pm.getPackageInfo(pkg, 0);
                return pkg;
            } catch (PackageManager.NameNotFoundException ignored) { }
        }
        return null;
    }

    static boolean isInstalled(Context c) {
        return installedPackage(c) != null;
    }

    /**
     * Opens MOXMUS Settings at {@code dest} if the app is installed.
     * @return true if an activity was started
     */
    static boolean open(Context c, String dest) {
        return open(c, dest, null, null);
    }

    /**
     * Opens MOXMUS Settings at {@code dest}. {@code server} and {@code code} are
     * optional 2.8.1 extras so Settings can redeem a password-less hand-off.
     * @return true if an activity was started
     */
    static boolean open(Context c, String dest, String server, String code) {
        if (c == null) return false;
        String pkg = installedPackage(c);
        if (pkg == null) return false;
        String d = normalizeDestination(dest);
        Intent i = new Intent(ACTION);
        i.setPackage(pkg);
        putExtras(i, d, server, code);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (i.resolveActivity(c.getPackageManager()) == null) {
            i = c.getPackageManager().getLaunchIntentForPackage(pkg);
            if (i == null) return false;
            putExtras(i, d, server, code);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        }
        try {
            c.startActivity(i);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** Destination, server and code for tests and for filling an Intent. Empty values are omitted. */
    static java.util.Map<String, String> extrasMap(String dest, String server, String code) {
        java.util.Map<String, String> m = new java.util.LinkedHashMap<>();
        m.put(EXTRA_DESTINATION, dest == null ? DEST_HOME : dest);
        if (server != null && !server.isEmpty()) m.put(EXTRA_SERVER, server);
        if (code != null && !code.isEmpty()) m.put(EXTRA_CODE, code);
        return m;
    }

    static void putExtras(Intent i, String dest, String server, String code) {
        if (i == null) return;
        for (java.util.Map.Entry<String, String> e : extrasMap(dest, server, code).entrySet()) {
            i.putExtra(e.getKey(), e.getValue());
        }
    }

    static String notInstalledMessage(String dest) {
        String d = normalizeDestination(dest);
        if (DEST_SETUP.equals(d))
            return "This server isn't set up yet. Install MOXMUS Settings, a separate app, to create the administrator account.";
        if (DEST_SHARE.equals(d))
            return "Adding a shared server is done in MOXMUS Settings. Install that app, then try again.";
        return "Server administration lives in MOXMUS Settings, a separate app. Install it, then try Open MOXMUS Settings again. This app is for watching.";
    }
}
