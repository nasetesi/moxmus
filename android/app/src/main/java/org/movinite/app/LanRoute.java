package org.movinite.app;

import org.json.JSONObject;

/**
 * 2.9.10: when the app reaches the server through its public name from the server's own network,
 * the server (2.9.5+) offers its LAN address at /api/same-network. The native player then fetches
 * the film straight from that address instead of going out to the internet and back.
 *
 * The offer is only taken when it is plain http(s) to a private IPv4 address, and only after that
 * address has answered /api/me for the signed-in session (see ServerApi.useLan). The WebView and
 * the saved server address are not changed.
 */
final class LanRoute {
    private LanRoute() {}

    /** The address to try, without a trailing slash, or null when the answer is not a usable offer. */
    static String accept(String json) {
        try {
            JSONObject o = new JSONObject(json == null || json.isEmpty() ? "{}" : json);
            if (!o.optBoolean("same", false)) return null;
            return clean(o.optString("url", ""));
        } catch (Exception e) {
            return null;
        }
    }

    static String clean(String url) {
        if (url == null) return null;
        String s = url.trim();
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        String rest;
        if (s.startsWith("http://")) rest = s.substring(7);
        else if (s.startsWith("https://")) rest = s.substring(8);
        else return null;
        if (rest.isEmpty() || rest.contains("/") || rest.contains("@") || rest.contains("?") || rest.contains("#")) return null;
        String host = rest;
        int colon = rest.lastIndexOf(':');
        if (colon >= 0) {
            host = rest.substring(0, colon);
            String port = rest.substring(colon + 1);
            if (!port.matches("\\d{1,5}")) return null;
            int p = Integer.parseInt(port);
            if (p < 1 || p > 65535) return null;
        }
        return isPrivateV4(host) ? s : null;
    }

    /** 10.0.0.0/8, 172.16.0.0/12 or 192.168.0.0/16, written as four plain numbers. */
    static boolean isPrivateV4(String host) {
        if (host == null || !host.matches("\\d{1,3}(\\.\\d{1,3}){3}")) return false;
        String[] p = host.split("\\.");
        int[] n = new int[4];
        for (int i = 0; i < 4; i++) {
            n[i] = Integer.parseInt(p[i]);
            if (n[i] > 255) return false;
        }
        if (n[0] == 10) return true;
        if (n[0] == 172 && n[1] >= 16 && n[1] <= 31) return true;
        return n[0] == 192 && n[1] == 168;
    }
}
