package org.movinite.app;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 2.5.0: the server calls behind Forgot password and "choose a new password" (server 2.7.0). No password, code or token is
 * ever logged or stored here; the session cookie goes straight to the WebView's cookie store (see Session).
 * The pure helpers (code format, error text, must_change_pw) are unit-tested.
 */
final class PasswordApi {
    /** A server answer: HTTP status (0 = could not connect), the human text, an optional machine code, the JSON body, Set-Cookie lines. */
    static final class Result {
        int status;
        String detail;
        String code;
        JSONObject json;
        final List<String> cookies = new ArrayList<>();
        String netError;
        boolean ok() { return status >= 200 && status < 300; }
    }

    private PasswordApi() {}

    /** The 8 letters of a reset code, upper case, without the dash or spaces. Empty if it is not 8 letters/digits. */
    static String normalizeCode(String s) {
        if (s == null) return "";
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < s.length(); i++) {
            char c = Character.toUpperCase(s.charAt(i));
            if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) b.append(c);
        }
        return b.length() == 8 ? b.toString() : "";
    }

    /** "ABCD-EFGH" for display */
    static String displayCode(String s) {
        String c = normalizeCode(s);
        return c.isEmpty() ? (s == null ? "" : s) : c.substring(0, 4) + "-" + c.substring(4);
    }

    /** FastAPI errors: {"detail": "text"} or {"detail": {"message": "text", "code": "x"}} plus an optional top-level "code". */
    static String detailOf(JSONObject j) {
        if (j == null) return null;
        Object d = j.opt("detail");
        if (d instanceof String) return ((String) d).isEmpty() ? null : (String) d;
        if (d instanceof JSONObject) {
            String m = ((JSONObject) d).optString("message", "");
            return m.isEmpty() ? null : m;
        }
        return null;
    }

    static String codeOf(JSONObject j) {
        if (j == null) return null;
        String c = j.optString("code", "");
        if (c.isEmpty() && j.opt("detail") instanceof JSONObject) c = ((JSONObject) j.opt("detail")).optString("code", "");
        return c.isEmpty() ? null : c;
    }

    /** GET /api/me answered must_change_pw: true (a temporary password was used). */
    static boolean mustChangePw(JSONObject me) { return me != null && me.optBoolean("must_change_pw", false); }

    /** "ms_session=abc" from the Set-Cookie lines, or null. */
    static String sessionCookie(List<String> setCookies) {
        for (String v : setCookies) {
            String t = v.trim();
            if (t.startsWith(Session.COOKIE + "=")) {
                int semi = t.indexOf(';');
                String kv = semi > 0 ? t.substring(0, semi) : t;
                if (kv.length() > Session.COOKIE.length() + 1) return kv;
            }
        }
        return null;
    }

    static Result call(String base, String method, String path, JSONObject body, String cookie) {
        Result r = new Result();
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(base + path).openConnection();
            c.setConnectTimeout(10000);
            c.setReadTimeout(20000);
            c.setRequestMethod(method);
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setRequestProperty("Accept", "application/json");
            c.setRequestProperty("User-Agent", "MediaServerAndroid/" + BuildConfigInfo.VERSION);
            if (cookie != null) c.setRequestProperty("Cookie", cookie);
            if (body != null) {
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                try (OutputStream os = c.getOutputStream()) { os.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
            }
            r.status = c.getResponseCode();
            for (Map.Entry<String, List<String>> h : c.getHeaderFields().entrySet()) {
                if (h.getKey() != null && h.getKey().equalsIgnoreCase("Set-Cookie")) r.cookies.addAll(h.getValue());
            }
            InputStream in = r.status >= 400 ? c.getErrorStream() : c.getInputStream();
            if (in != null) {
                StringBuilder sb = new StringBuilder();
                try (BufferedReader rd = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = rd.readLine()) != null && sb.length() < 65536) sb.append(line);
                }
                try { r.json = new JSONObject(sb.toString()); } catch (Exception ignore) { r.json = null; }
            }
            r.detail = detailOf(r.json);
            r.code = codeOf(r.json);
            c.disconnect();
        } catch (javax.net.ssl.SSLException e) {
            r.netError = "Can't connect securely to the server (certificate problem)";
        } catch (java.io.IOException e) {
            r.netError = "Can't reach the server. Check your internet connection, or that the server is on.";
        } catch (Exception e) {
            r.netError = "Something went wrong (" + e.getClass().getSimpleName() + ")";
        }
        return r;
    }

    /** What to show for a failed call. */
    static String message(Result r) {
        if (r.netError != null) return r.netError;
        if (r.detail != null) return r.detail;
        if (r.status == 429) return "Too many tries. Wait a few minutes.";
        return "The server answered HTTP " + r.status;
    }
}
