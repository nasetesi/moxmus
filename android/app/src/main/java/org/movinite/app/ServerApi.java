package org.movinite.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.webkit.CookieManager;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * Talks to the MOXMUS server with the WebView's login cookie. The cookie is never logged.
 */
final class ServerApi {
    /** Where requests go. Normally the saved server address; the player may move it to the LAN address (2.9.10). */
    volatile String base;
    /** The saved server address. */
    final String home;
    private final String cookie;

    ServerApi(Context c) {
        String b = Prefs.serverUrl(c);
        this.base = b == null ? "" : b;
        this.home = this.base;
        this.cookie = (b == null) ? null : CookieManager.getInstance().getCookie(b);
    }

    boolean signedIn() { return cookie != null && !cookie.isEmpty(); }

    HttpURLConnection open(String pathAndQuery) throws Exception {
        String url = pathAndQuery.startsWith("http") ? pathAndQuery : base + pathAndQuery;
        HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(30000);
        conn.setInstanceFollowRedirects(true);
        if (cookie != null) conn.setRequestProperty("Cookie", cookie);
        conn.setRequestProperty("Accept", "*/*");
        conn.setRequestProperty("User-Agent", "Movinite-Android/" + BuildConfigInfo.VERSION);
        return conn;
    }

    String getText(String pathAndQuery) throws Exception {
        HttpURLConnection conn = open(pathAndQuery);
        try {
            int code = conn.getResponseCode();
            InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String body = read(in);
            if (code >= 400) throw new ApiException(code, body);
            return body;
        } finally { conn.disconnect(); }
    }

    JSONObject getJson(String pathAndQuery) throws Exception {
        String body = getText(pathAndQuery);
        return new JSONObject(body.isEmpty() ? "{}" : body);
    }

    org.json.JSONArray getJsonArray(String pathAndQuery) throws Exception {
        String body = getText(pathAndQuery);
        return new org.json.JSONArray(body.isEmpty() ? "[]" : body);
    }

    JSONObject postJson(String path, JSONObject body) throws Exception {
        return postJson(path, body, 30_000);
    }

    JSONObject postJson(String path, JSONObject body, int readTimeoutMs) throws Exception {
        HttpURLConnection conn = open(path);
        if (readTimeoutMs > 0) conn.setReadTimeout(readTimeoutMs);
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        byte[] raw = (body == null ? "{}" : body.toString()).getBytes(StandardCharsets.UTF_8);
        try (OutputStream os = conn.getOutputStream()) { os.write(raw); }
        try {
            int code = conn.getResponseCode();
            InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String resp = read(in);
            if (code >= 400) throw new ApiException(code, resp);
            return new JSONObject(resp.isEmpty() ? "{\"ok\":true}" : resp);
        } finally { conn.disconnect(); }
    }

    JSONObject putJson(String path, JSONObject body) throws Exception {
        HttpURLConnection conn = open(path);
        conn.setRequestMethod("PUT");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        byte[] raw = (body == null ? "{}" : body.toString()).getBytes(StandardCharsets.UTF_8);
        try (OutputStream os = conn.getOutputStream()) { os.write(raw); }
        try {
            int code = conn.getResponseCode();
            InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String resp = read(in);
            if (code >= 400) throw new ApiException(code, resp);
            return new JSONObject(resp.isEmpty() ? "{\"ok\":true}" : resp);
        } finally { conn.disconnect(); }
    }

    /** 2.9.6: a caption file with its status. 202 means the server is still preparing the track. */
    static final class Vtt {
        final int code;
        final String body;
        final int retryAfterS;
        Vtt(int code, String body, int retryAfterS) { this.code = code; this.body = body; this.retryAfterS = retryAfterS; }
        boolean pending() { return code == 202; }
    }

    Vtt getVtt(String pathAndQuery) throws Exception {
        HttpURLConnection conn = open(pathAndQuery);
        conn.setUseCaches(false);
        try {
            int code = conn.getResponseCode();
            InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String body = read(in);
            if (code >= 400) throw new ApiException(code, body);
            int retry = 3;
            try { retry = Integer.parseInt(conn.getHeaderField("Retry-After")); } catch (Exception ignored) { }
            return new Vtt(code, body, Math.max(1, Math.min(retry, 15)));
        } finally { conn.disconnect(); }
    }

    Bitmap getBitmap(String pathAndQuery) throws Exception {
        HttpURLConnection conn = open(pathAndQuery);
        try (InputStream in = conn.getInputStream()) {
            return BitmapFactory.decodeStream(in);
        } finally { conn.disconnect(); }
    }

    boolean onLan() { return !base.equals(home); }

    void useHome() { base = home; }

    /**
     * 2.9.10: ask the server whether this device is on its own network and, if so, move this
     * object's requests to the LAN address it offers. The address must be a plain private one and
     * must answer /api/me for this session first. Never throws; false leaves everything as it was.
     */
    boolean tryLan() {
        if (!signedIn() || home.isEmpty() || onLan()) return false;
        try {
            String lan = LanRoute.accept(getText("/api/same-network"));
            if (lan == null || lan.equals(home)) return false;
            HttpURLConnection conn = open(lan + "/api/me");
            conn.setConnectTimeout(3000);
            conn.setReadTimeout(4000);
            conn.setInstanceFollowRedirects(false);
            try {
                if (conn.getResponseCode() != 200) return false;
            } finally { conn.disconnect(); }
            base = lan;
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** Cookie header for ExoPlayer — same session as the WebView, not passed through JavaScript. */
    String cookieHeader() { return cookie; }

    private static String read(InputStream in) throws Exception {
        if (in == null) return "";
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
        return bo.toString("UTF-8");
    }

    static final class ApiException extends Exception {
        final int code;
        ApiException(int code, String body) {
            super(message(code, body));
            this.code = code;
        }
        private static String message(int code, String body) {
            if (code == 401 || code == 403) return "Your session has ended. Please sign in again.";
            try {
                JSONObject o = new JSONObject(body == null ? "{}" : body);
                if (o.has("detail")) return o.optString("detail");
            } catch (Exception ignored) { }
            return "The server answered HTTP " + code;
        }
    }
}
