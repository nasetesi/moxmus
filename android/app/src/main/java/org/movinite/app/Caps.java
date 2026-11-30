package org.movinite.app;

import android.content.Context;
import android.content.res.Configuration;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.os.Build;
import android.util.DisplayMetrics;
import android.view.Display;
import android.view.WindowManager;

import androidx.media3.common.C;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.exoplayer.audio.AudioCapabilities;

import org.json.JSONObject;

/**
 * Real decoder, display and audio-passthrough capabilities, so the server can prefer
 * Direct Play of HEVC / HDR / surround instead of guessing from a WebView.
 */
@UnstableApi
final class Caps {
    private Caps() {}

    private static boolean decoder(String mime) {
        try {
            for (MediaCodecInfo i : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                if (i.isEncoder()) continue;
                for (String t : i.getSupportedTypes()) if (t.equalsIgnoreCase(mime)) return true;
            }
        } catch (Exception ignored) { }
        return false;
    }

    /** Highest height this mime can decode at 30 fps, else 0. */
    private static int maxHeight(String mime) {
        int best = 0;
        try {
            for (MediaCodecInfo i : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                if (i.isEncoder()) continue;
                try {
                    MediaCodecInfo.CodecCapabilities caps = i.getCapabilitiesForType(mime);
                    if (caps == null || caps.getVideoCapabilities() == null) continue;
                    MediaCodecInfo.VideoCapabilities v = caps.getVideoCapabilities();
                    for (int h : new int[]{2160, 1440, 1080, 720}) {
                        int w = h == 2160 ? 3840 : h == 1440 ? 2560 : h == 1080 ? 1920 : 1280;
                        if (h <= best) continue;
                        try {
                            if (v.areSizeAndRateSupported(w, h, 30)) best = Math.max(best, h);
                        } catch (Exception ignored) { }
                    }
                } catch (IllegalArgumentException ignored) { }
            }
        } catch (Exception ignored) { }
        return best;
    }

    private static boolean hevcMain10() {
        try {
            for (MediaCodecInfo i : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                if (i.isEncoder()) continue;
                try {
                    MediaCodecInfo.CodecCapabilities caps = i.getCapabilitiesForType("video/hevc");
                    if (caps == null || caps.profileLevels == null) continue;
                    for (MediaCodecInfo.CodecProfileLevel p : caps.profileLevels) {
                        if (p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10
                            || p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10
                            || (Build.VERSION.SDK_INT >= 29 && p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10Plus))
                            return true;
                    }
                } catch (IllegalArgumentException ignored) { }
            }
        } catch (Exception ignored) { }
        return false;
    }

    /**
     * True when a HEVC decoder can play this size. {@code main10} requires Main10 (or HDR10);
     * otherwise Main or Main10 counts.
     */
    static boolean hevcAt(int width, int height, boolean main10, int fps) {
        try {
            for (MediaCodecInfo i : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                if (i.isEncoder()) continue;
                try {
                    MediaCodecInfo.CodecCapabilities caps = i.getCapabilitiesForType("video/hevc");
                    if (caps == null || caps.getVideoCapabilities() == null) continue;
                    if (main10 && !hasHevcMain10(caps)) continue;
                    if (!main10 && !hasHevcMainOrMain10(caps)) continue;
                    MediaCodecInfo.VideoCapabilities v = caps.getVideoCapabilities();
                    if (v.areSizeAndRateSupported(width, height, fps)) return true;
                } catch (IllegalArgumentException ignored) { }
            }
        } catch (Exception ignored) { }
        return false;
    }

    private static boolean hasHevcMain10(MediaCodecInfo.CodecCapabilities caps) {
        if (caps == null || caps.profileLevels == null) return false;
        for (MediaCodecInfo.CodecProfileLevel p : caps.profileLevels) {
            if (p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10
                || p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10
                || (Build.VERSION.SDK_INT >= 29 && p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10Plus))
                return true;
        }
        return false;
    }

    private static boolean hasHevcMainOrMain10(MediaCodecInfo.CodecCapabilities caps) {
        if (caps == null || caps.profileLevels == null) return true; // type is supported; treat as Main
        for (MediaCodecInfo.CodecProfileLevel p : caps.profileLevels) {
            if (p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain
                || p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10
                || p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10
                || (Build.VERSION.SDK_INT >= 29 && p.profile == MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10Plus))
                return true;
        }
        return false;
    }

    /**
     * 4K is offered when the HEVC decoder can do 3840×2160 (Main or Main10) and the panel
     * is a high-resolution phone or TV (long edge at least 1920 px). The server still applies
     * its own display cap (2.7.7 requires ~3840 px for a 4K profile).
     */
    static boolean offer4k(int panelLongPx, boolean hevc4k) {
        return hevc4k && panelLongPx >= 1920;
    }

    /** 2.8.8: a phone's panel must be this long (S24 Ultra: 3120) before its quality menu may list 4K. */
    static final int PHONE_4K_PANEL_MIN = 3000;

    /**
     * 2.8.8: 4K transcode on a phone: a high-resolution panel (3000 px or more on its long edge, S24 Ultra class) and a
     * decoder that does 4K HEVC. Televisions keep the old rule ({@link #offer4k(int, boolean)}).
     */
    static boolean offer4kPhone(int panelLongPx, boolean hevc4k) {
        return hevc4k && panelLongPx >= PHONE_4K_PANEL_MIN;
    }

    /** 2.8.8: may the Quality menu list a 2160p row? Televisions always (the server decides); a phone only with soft4k. */
    static boolean menuAllows4k(JSONObject caps) {
        if (caps == null) return false;
        return !caps.optBoolean("soft", false) || caps.optBoolean("soft4k", false);
    }

    /** Long edge of a WxH rectangle. */
    static int longEdge(int w, int h) {
        return Math.max(w, h);
    }

    static JSONObject detect(Context c) {
        JSONObject o = new JSONObject();
        try {
            boolean hevc = decoder("video/hevc");
            o.put("h264", true);
            o.put("hevc", hevc);
            o.put("hevc10", hevc && hevcMain10());
            o.put("av1", decoder("video/av01"));
            o.put("vp9", decoder("video/x-vnd.on2.vp9"));
            o.put("aac", true);
            boolean ac3 = false, eac3 = false, dts = false, truehd = false;
            try {
                AudioCapabilities ac = AudioCapabilities.getCapabilities(c);
                ac3 = ac.supportsEncoding(C.ENCODING_AC3);
                eac3 = ac.supportsEncoding(C.ENCODING_E_AC3)
                    || (Build.VERSION.SDK_INT >= 29 && ac.supportsEncoding(C.ENCODING_E_AC3_JOC));
                dts = ac.supportsEncoding(C.ENCODING_DTS)
                    || ac.supportsEncoding(C.ENCODING_DTS_HD);
                truehd = ac.supportsEncoding(C.ENCODING_DOLBY_TRUEHD);
            } catch (Exception ignored) { }
            // Also count a software decoder as playable (decoded, not passthrough).
            if (decoder("audio/ac3")) ac3 = true;
            if (decoder("audio/eac3")) eac3 = true;
            if (decoder("audio/vnd.dts")) dts = true;
            if (decoder("audio/true-hd")) truehd = true;
            o.put("ac3", ac3);
            o.put("eac3", eac3);
            o.put("dts", dts);
            o.put("truehd", truehd);
            o.put("surr", (ac3 || eac3 || dts || truehd) ? 6 : 6); // ExoPlayer decodes 5.1 AAC too
            int maxh = 1080, maxw = 1920;
            boolean hdr = false, hdr10 = false, hlg = false, dv = false;
            try {
                WindowManager wm = (WindowManager) c.getSystemService(Context.WINDOW_SERVICE);
                Display d = wm.getDefaultDisplay();
                DisplayMetrics m = new DisplayMetrics();
                d.getRealMetrics(m);
                maxw = Math.max(m.widthPixels, m.heightPixels);
                maxh = Math.min(m.widthPixels, m.heightPixels);
                if (Build.VERSION.SDK_INT >= 23) {
                    Display.Mode mode = d.getMode();
                    if (mode != null) {
                        maxw = Math.max(mode.getPhysicalWidth(), mode.getPhysicalHeight());
                        maxh = Math.min(mode.getPhysicalWidth(), mode.getPhysicalHeight());
                    }
                    if (Build.VERSION.SDK_INT >= 23) {
                        Display.Mode[] modes = d.getSupportedModes();
                        if (modes != null) {
                            for (Display.Mode md : modes) {
                                int w = Math.max(md.getPhysicalWidth(), md.getPhysicalHeight());
                                int h = Math.min(md.getPhysicalWidth(), md.getPhysicalHeight());
                                if (w * h > maxw * maxh) { maxw = w; maxh = h; }
                            }
                        }
                    }
                }
                if (Build.VERSION.SDK_INT >= 24 && d.getHdrCapabilities() != null) {
                    int[] types = d.getHdrCapabilities().getSupportedHdrTypes();
                    if (types != null) {
                        for (int t : types) {
                            hdr = true;
                            if (t == Display.HdrCapabilities.HDR_TYPE_HDR10
                                || (Build.VERSION.SDK_INT >= 29 && t == Display.HdrCapabilities.HDR_TYPE_HDR10_PLUS))
                                hdr10 = true;
                            if (t == Display.HdrCapabilities.HDR_TYPE_HLG) hlg = true;
                            if (t == Display.HdrCapabilities.HDR_TYPE_DOLBY_VISION) dv = true;
                        }
                    }
                }
            } catch (Exception ignored) { }
            int decHevc = maxHeight("video/hevc");
            int decH264 = maxHeight("video/avc");
            // 2.8.2: also ask MediaCodecInfo whether HEVC Main / Main10 can do 4K at 30 fps.
            boolean hevc4k = hevcAt(3840, 2160, false, 30);
            boolean hevc104k = hevcAt(3840, 2160, true, 30);
            if (hevc4k && decHevc < 2160) decHevc = 2160;
            boolean television = false;
            try {
                television = (c.getResources().getConfiguration().uiMode
                    & Configuration.UI_MODE_TYPE_MASK) == Configuration.UI_MODE_TYPE_TELEVISION;
            } catch (Exception ignored) { }
            // A 4K television's Composition often reports 1920×1080 even when the panel is
            // 4K (Philips / Funai: wm size 1920×1080, sys.display-size 3840×2160). On TV only,
            // take the larger of the Display mode and sys.display-size. Phones are unchanged.
            if (maxh < 720) maxh = 1080;
            int[] panel = televisionPanel(maxw, maxh, television, panelSize(c));
            maxw = panel[0];
            maxh = panel[1];
            o.put("maxw", maxw);
            o.put("maxh", binHeight(maxh));
            o.put("disp", maxw);
            o.put("maxHevc", decHevc);
            o.put("maxH264", decH264);
            o.put("hevc4k", hevc4k);
            o.put("hevc104k", hevc104k);
            o.put("soft", !television);
            // 2.8.8: a high-resolution phone tells the server it may be sent 4K (soft=2); anything else stays soft=1
            o.put("soft4k", !television && offer4kPhone(maxw, hevc4k));
            o.put("hdr", hdr);
            o.put("hdr10", hdr10);
            o.put("hlg", hlg);
            o.put("dv", dv);
            o.put("mkv", true);
            o.put("native", true);
        } catch (Exception ignored) { }
        return o;
    }

    /** Bin a raw panel height into the rungs the server already understands. */
    static int binHeight(int maxh) {
        if (maxh >= 2000) return 2160;
        if (maxh >= 1400) return 1440;
        if (maxh >= 1000) return 1080;
        return maxh;
    }

    /** Parse a {@code 3840x2160} / {@code 3840X2160} string. Null if missing or invalid. */
    static int[] parseWxH(String s) {
        if (s == null) return null;
        String t = s.trim();
        int x = t.toLowerCase().indexOf('x');
        if (x <= 0 || x == t.length() - 1) return null;
        try {
            int w = Integer.parseInt(t.substring(0, x).trim());
            int h = Integer.parseInt(t.substring(x + 1).trim());
            if (w < 320 || h < 320 || w > 7680 || h > 4320) return null;
            return new int[]{w, h};
        } catch (NumberFormatException e) {
            return null;
        }
    }

    /**
     * On a television, prefer the physical panel when Android's Display mode is only the
     * 1080p UI composition. {@code sysDisplaySize} is ignored on phones so S24 Ultra
     * stays at its Display long edge (3120).
     */
    static int[] televisionPanel(int modeW, int modeH, boolean television, String sysDisplaySize) {
        int w = Math.max(0, modeW), h = Math.max(0, modeH);
        if (!television) return new int[]{w, h};
        int[] phy = parseWxH(sysDisplaySize);
        if (phy == null) return new int[]{w, h};
        int longPx = Math.max(phy[0], phy[1]);
        int shortPx = Math.min(phy[0], phy[1]);
        if (longPx > Math.max(w, h)) {
            w = longPx;
            h = shortPx;
        }
        return new int[]{w, h};
    }

    /**
     * The physical panel size a television publishes, e.g. 3840x2160 on a 4K set whose UI is 1080p.
     * {@code sys.display-size} up to Android 8 (Philips), {@code vendor.display-size} from Android 9
     * (2.9.7: the Sony BRAVIA only has this one, so 2.9.5 still saw it as a 1080p panel).
     */
    static String sysDisplaySize() {
        return firstPanelSize(prop("sys.display-size"), prop("vendor.display-size"));
    }

    /** The first value that parses as WxH, else "". */
    static String firstPanelSize(String... values) {
        if (values == null) return "";
        for (String v : values) if (parseWxH(v) != null) return v.trim();
        return "";
    }

    private static String prop(String name) {
        try {
            Class<?> c = Class.forName("android.os.SystemProperties");
            Object v = c.getMethod("get", String.class).invoke(null, name);
            return v == null ? "" : v.toString();
        } catch (Exception ignored) {
            return "";
        }
    }

    /** Sony 4K sets that publish no size property still declare this feature. */
    static String panelSize(Context c) {
        String s = sysDisplaySize();
        if (!s.isEmpty()) return s;
        try {
            if ("Sony".equalsIgnoreCase(Build.MANUFACTURER) && Build.MODEL != null && Build.MODEL.startsWith("BRAVIA")
                && c.getPackageManager().hasSystemFeature("com.sony.dtv.hardware.panel.qfhd"))
                return "3840x2160";
        } catch (Exception ignored) { }
        return "";
    }

    /** Query string the item-detail and HLS endpoints understand (no leading ?). */
    static String asQuery(JSONObject o) {
        if (o == null) o = new JSONObject();
        StringBuilder sb = new StringBuilder("native=1");
        String[] flags = {"hevc", "hevc10", "av1", "vp9", "ac3", "eac3", "dts", "truehd",
            "hdr10", "hlg", "dv", "mkv", "hdr"};
        for (String k : flags) {
            if (o.optBoolean(k, false)) sb.append("&").append(k).append("=1");
        }
        if (o.optBoolean("ac3", false) || o.optBoolean("eac3", false)) sb.append("&acopy=1");
        int surr = o.optInt("surr", 0);
        if (surr >= 6 || o.optBoolean("ac3") || o.optBoolean("eac3") || o.optBoolean("dts") || o.optBoolean("truehd"))
            sb.append("&surr=6");
        if (o.optBoolean("soft", false)) sb.append(o.optBoolean("soft4k", false) ? "&soft=2" : "&soft=1");
        int maxh = o.optInt("maxh", 0);
        int disp = o.optInt("disp", 0);
        if (disp <= 0 && maxh > 0) disp = Math.max(maxh == 2160 ? 3840 : maxh * 16 / 9, maxh);
        if (maxh > 0) sb.append("&maxh=").append(maxh);
        if (disp > 0) sb.append("&disp=").append(disp);
        int dec = Math.max(o.optInt("maxHevc", 0), o.optInt("maxH264", 0));
        if (dec >= 2160) sb.append("&dec=3840");
        else if (dec >= 1440) sb.append("&dec=2560");
        else if (dec >= 1080) sb.append("&dec=1920");
        return sb.toString();
    }
}
