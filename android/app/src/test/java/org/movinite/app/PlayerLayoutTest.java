package org.movinite.app;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

import org.junit.Test;

/**
 * 2.8.6: catch the 2.8.5 ClassCastException — skip / play IDs differ by layout
 * (ImageButton on the phone; they used to be Button on television). Those IDs
 * must be bound as View, not Button. 2.9.0: television now also uses ImageButton,
 * still bound as View, with a focus-order check for the D-pad.
 */
public class PlayerLayoutTest {
    private static final Pattern ID = Pattern.compile("<(\\w+)\\b[^>]*android:id=\"@\\+id/([a-z0-9_]+)\"");
    private static final Pattern BUTTON_FIELD = Pattern.compile("\\bButton\\s+([A-Za-z0-9_,\\s]+);");

    /** IDs PlayerActivity assigns to a Button field (must be <Button> in every layout that has them). */
    private static final Set<String> BUTTON_IDS = set(
        "btn_audio", "btn_subs", "btn_quality",
        "btn_intro", "btn_credits", "btn_playnow", "btn_cancel");

    /** IDs that differ by layout (Button vs ImageButton) and must be bound as View. */
    private static final Set<String> VIEW_IDS = set(
        "btn_play", "btn_back10", "btn_fwd10", "btn_close",
        "btn_back", "btn_pip", "btn_captions", "btn_gear");

    @Test public void phoneSkipButtonsAreImageButtons() throws Exception {
        Map<String, String> phone = widgets(layout("layout/activity_player.xml"));
        assertEqualsTag("ImageButton", phone.get("btn_back10"));
        assertEqualsTag("ImageButton", phone.get("btn_fwd10"));
        assertEqualsTag("ImageButton", phone.get("btn_play"));
    }

    @Test public void televisionSkipButtonsAreImageButtons() throws Exception {
        Map<String, String> tv = widgets(layout("layout-television/activity_player.xml"));
        assertEqualsTag("ImageButton", tv.get("btn_back10"));
        assertEqualsTag("ImageButton", tv.get("btn_fwd10"));
        assertEqualsTag("ImageButton", tv.get("btn_play"));
    }

    @Test public void televisionHasMinimalChromeAndNoPipOrClose() throws Exception {
        Map<String, String> tv = widgets(layout("layout-television/activity_player.xml"));
        for (String id : new String[] {
            "title", "title_meta", "quality_badge", "transport",
            "btn_play", "btn_back10", "btn_fwd10",
            "btn_captions", "btn_gear", "seek", "t_cur", "t_end",
            "skip_cue_back", "skip_cue_fwd", "menu", "captions_menu"
        }) {
            assertNotNull("TV layout missing @" + id, tv.get(id));
        }
        assertTrue("TV skip/play must be bound as View (same as the phone)", tv.get("btn_play").equals("ImageButton"));
        // No PiP or Close on television — Back hides chrome, then exits.
        if (tv.get("btn_pip") != null) fail("TV layout should not include PiP");
        if (tv.get("btn_close") != null) fail("TV layout should not include Close / X");
        if (tv.get("btn_audio") != null) fail("TV Audio should live in the gear sheet, not the transport row");
        if (tv.get("btn_quality") != null) fail("TV Quality should live in the gear sheet, not the transport row");
    }

    @Test public void televisionFocusOrderIsPlayThenSkipThenCaptionsThenSeek() throws Exception {
        String xml = new String(java.nio.file.Files.readAllBytes(layout("layout-television/activity_player.xml")),
            java.nio.charset.StandardCharsets.UTF_8);
        assertTrue("play should be the default focus", xml.contains("android:focusedByDefault=\"true\"") && xml.contains("btn_play"));
        assertNext(xml, "btn_back10", "right", "btn_play");
        assertNext(xml, "btn_play", "left", "btn_back10");
        assertNext(xml, "btn_play", "right", "btn_fwd10");
        assertNext(xml, "btn_fwd10", "left", "btn_play");
        assertNext(xml, "btn_captions", "right", "btn_quality_icon");
        assertNext(xml, "btn_quality_icon", "right", "btn_gear");
        assertNext(xml, "btn_quality_icon", "left", "btn_captions");
        assertNext(xml, "btn_quality_icon", "down", "seek");
        assertNext(xml, "btn_gear", "left", "btn_quality_icon");
        assertNext(xml, "btn_captions", "down", "seek");
        assertNext(xml, "btn_gear", "down", "seek");
        assertNext(xml, "seek", "up", "btn_captions");
        assertNext(xml, "btn_play", "down", "btn_captions");
    }

    private static void assertNext(String xml, String id, String dir, String target) {
        String needle = "android:id=\"@+id/" + id + "\"";
        int at = xml.indexOf(needle);
        if (at < 0) fail("missing @" + id);
        int start = xml.lastIndexOf("<", at);
        int end = xml.indexOf("/>", at);
        if (end < 0) end = xml.indexOf("</", at);
        if (start < 0 || end < 0) fail("could not bound @" + id);
        String block = xml.substring(start, Math.min(xml.length(), end + 2));
        String cap = dir.substring(0, 1).toUpperCase(java.util.Locale.US) + dir.substring(1);
        String attr = "android:nextFocus" + cap + "=\"@+id/" + target + "\"";
        if (!block.contains(attr))
            fail("@" + id + " should " + attr + " in:\n" + block);
    }

    @Test public void buttonFieldsAreButtonsInEveryLayout() throws Exception {
        for (Path xml : playerLayouts()) {
            Map<String, String> tags = widgets(xml);
            for (String id : BUTTON_IDS) {
                String tag = tags.get(id);
                if (tag == null) continue;
                if (!"Button".equals(tag))
                    fail(xml.getFileName() + ": @" + id + " is <" + tag + "> but PlayerActivity binds it as Button");
            }
        }
    }

    @Test public void mixedPhoneTvControlsAreBoundAsView() throws Exception {
        String src = javaSource();
        assertFalse("btnBack10 must be View, not Button (phone layout uses ImageButton)",
            declaresButton(src, "btnBack10"));
        assertFalse("btnFwd10 must be View, not Button (phone layout uses ImageButton)",
            declaresButton(src, "btnFwd10"));
        assertFalse("btnPlay must be View, not Button",
            declaresButton(src, "btnPlay"));
        assertTrue("btnBack10 should be declared as View", src.contains("View btnBack10") || src.contains("btnBack10,") || src.matches("(?s).*\\bView\\b[^;]*btnBack10.*"));
        // stronger: the field line
        assertTrue(src.contains("private View btnBack10") || src.contains("View btnBack10,") || src.contains("View btnPlay") && src.contains("btnBack10"));
        for (Path xml : playerLayouts()) {
            Map<String, String> tags = widgets(xml);
            for (String id : VIEW_IDS) {
                String tag = tags.get(id);
                if (tag == null) continue;
                assertTrue(xml + " @" + id + " should be a clickable view, was " + tag,
                    "Button".equals(tag) || "ImageButton".equals(tag) || "ImageView".equals(tag) || "View".equals(tag));
            }
        }
    }

    private static boolean declaresButton(String src, String field) {
        Matcher m = BUTTON_FIELD.matcher(src);
        while (m.find()) {
            String names = m.group(1).replace(" ", "");
            for (String n : names.split(",")) {
                if (field.equals(n)) return true;
            }
        }
        return false;
    }

    private static void assertEqualsTag(String expected, String actual) {
        if (!expected.equals(actual))
            fail("expected <" + expected + "> but was <" + actual + ">");
    }

    private static Set<String> set(String... s) {
        Set<String> out = new HashSet<>();
        for (String x : s) out.add(x);
        return out;
    }

    private static Map<String, String> widgets(Path xml) throws IOException {
        String t = new String(Files.readAllBytes(xml), StandardCharsets.UTF_8);
        // flatten so id and tag can be on different lines
        Map<String, String> out = new HashMap<>();
        Matcher m = ID.matcher(t);
        while (m.find()) out.put(m.group(2), m.group(1));
        return out;
    }

    private static Path layout(String rel) throws IOException {
        Path p = resRoot().resolve(rel);
        if (!Files.exists(p)) fail("missing layout " + p);
        return p;
    }

    private static Iterable<Path> playerLayouts() throws IOException {
        Set<Path> found = new HashSet<>();
        try (Stream<Path> s = Files.walk(resRoot())) {
            s.filter(p -> p.getFileName().toString().equals("activity_player.xml"))
                .forEach(found::add);
        }
        assertFalse("expected player layouts under " + resRoot(), found.isEmpty());
        return found;
    }

    private static String javaSource() throws IOException {
        Path p = sourceRoot().resolve("app/src/main/java/org/movinite/app/PlayerActivity.java");
        if (!Files.exists(p))
            p = sourceRoot().resolve("src/main/java/org/movinite/app/PlayerActivity.java");
        if (!Files.exists(p)) fail("PlayerActivity.java not found from " + sourceRoot());
        return new String(Files.readAllBytes(p), StandardCharsets.UTF_8);
    }

    private static Path resRoot() throws IOException {
        Path src = sourceRoot();
        Path a = src.resolve("app/src/main/res");
        if (Files.isDirectory(a)) return a;
        Path b = src.resolve("src/main/res");
        if (Files.isDirectory(b)) return b;
        fail("res not found from " + src);
        return src;
    }

    private static Path sourceRoot() throws IOException {
        Path dir = Paths.get("").toAbsolutePath();
        for (int i = 0; i < 6 && dir != null; i++) {
            if (Files.exists(dir.resolve("app/src/main/res/layout/activity_player.xml"))
                || Files.exists(dir.resolve("src/main/res/layout/activity_player.xml")))
                return dir;
            dir = dir.getParent();
        }
        // Gradle often uses app/ as user.dir
        Path cwd = Paths.get(System.getProperty("user.dir", ".")).toAbsolutePath();
        if (Files.exists(cwd.resolve("src/main/res/layout/activity_player.xml"))) return cwd;
        fail("could not locate android sources from " + cwd);
        return cwd;
    }
}
