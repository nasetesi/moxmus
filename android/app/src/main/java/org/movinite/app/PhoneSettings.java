package org.movinite.app;

/**
 * 2.8.0: labels and phone-only route policy for the player-only phone app.
 * Admin Settings move to the separate Movinite Settings app. Pure Java so
 * unit tests can run on the JVM. Television mode is unchanged (see TvSettings).
 */
final class PhoneSettings {
    private PhoneSettings() {}

    /** Host (and non-default port) of a server URL, or "" if it can't be parsed. */
    static String hostOf(String serverUrl) {
        return TvSettings.hostOf(serverUrl);
    }

    static String userLabel(String name, String username) {
        return TvSettings.userLabel(name, username);
    }

    static String serverLabel(String serverName, String host) {
        return TvSettings.serverLabel(serverName, host);
    }

    /** "App  2.8.0  (build 30)" */
    static String appVersionLabel(String versionName, int versionCode) {
        String v = (versionName == null || versionName.isEmpty()) ? "?" : versionName;
        return "App  " + v + "  (build " + versionCode + ")";
    }

    /** "Server  2.7.3" — kept separate from the app version so they are not mixed up. */
    static String serverVersionLabel(String serverVersion) {
        String v = serverVersion == null ? "" : serverVersion.trim();
        if (v.isEmpty()) return "Server  —";
        return "Server  " + v;
    }

    /**
     * Phone player: admin and Settings routes that should not be shown in the WebView.
     * Home, Search, library/item pages, Downloads, My List, pair, and user-invite links stay.
     */
    static boolean hidePhoneHash(String hash) {
        String top = topOf(hash);
        if (top.isEmpty()) return false;
        switch (top) {
            case "settings":
            case "add-share":
            case "activity":
            case "status":
            case "invites":
                return true;
            default:
                return false;
        }
    }

    /** Web Settings / My account — open the native Account screen instead. */
    static boolean isAccountHash(String hash) {
        return "settings".equals(topOf(hash));
    }

    /** Adding a shared server belongs in Movinite Settings. */
    static boolean isShareHandOff(String hash) {
        return "add-share".equals(topOf(hash));
    }

    static String topOf(String hash) {
        String h = hash == null ? "" : hash.trim();
        int k = h.indexOf('#');
        if (k >= 0) h = h.substring(k + 1);
        if (h.startsWith("/")) h = h.substring(1);
        if (h.isEmpty()) return "";
        String top = h.split("[/?]", 2)[0].toLowerCase();
        return top;
    }
}
