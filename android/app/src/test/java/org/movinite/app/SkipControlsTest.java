package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.junit.Test;

public class SkipControlsTest {
    @Test public void leftSeeksBackAndRightSeeksForward() {
        assertEquals(-10_000L, SkipControls.LEFT_MS);
        assertEquals(10_000L, SkipControls.RIGHT_MS);
        assertEquals(-10_000L, SkipControls.seekMs(true));
        assertEquals(10_000L, SkipControls.seekMs(false));
    }

    @Test public void doubleTapThirdsMatchSkipButtons() {
        assertEquals(NativePlay.TAP_BACK, NativePlay.doubleTapAction(10, 900));
        assertEquals(NativePlay.TAP_FWD, NativePlay.doubleTapAction(890, 900));
        assertEquals(SkipControls.LEFT_MS, NativePlay.TAP_BACK * 10_000L);
        assertEquals(SkipControls.RIGHT_MS, NativePlay.TAP_FWD * 10_000L);
    }

    @Test public void phoneLeftButtonIsRewindAndRightIsForward() throws Exception {
        String xml = read("app/src/main/res/layout/activity_player.xml",
            "src/main/res/layout/activity_player.xml");
        int transport = xml.indexOf("android:id=\"@+id/transport\"");
        assertTrue("transport row missing", transport > 0);
        String row = xml.substring(transport, xml.indexOf("</LinearLayout>", transport));
        int back = row.indexOf("android:id=\"@+id/btn_back10\"");
        int play = row.indexOf("android:id=\"@+id/btn_play\"");
        int fwd = row.indexOf("android:id=\"@+id/btn_fwd10\"");
        assertTrue("left, play, then right", back >= 0 && play > back && fwd > play);
        assertTrue(row.contains("@drawable/ic_skip_back"));
        assertTrue(row.contains("@drawable/ic_skip_fwd"));
        // src for back10 is rewind, src for fwd10 is forward
        String backBtn = row.substring(back, play);
        String fwdBtn = row.substring(fwd);
        assertTrue(backBtn.contains("@drawable/ic_skip_back"));
        assertFalse(backBtn.contains("@drawable/ic_skip_fwd"));
        assertTrue(fwdBtn.contains("@drawable/ic_skip_fwd"));
        assertFalse(fwdBtn.contains("@drawable/ic_skip_back"));
    }

    @Test public void rewindIconTipsLeftAndForwardTipsRightAndDoesNotAutoMirror() throws Exception {
        String back = read(
            "app/src/main/res/drawable/ic_skip_back.xml",
            "src/main/res/drawable/ic_skip_back.xml");
        String fwd = read(
            "app/src/main/res/drawable/ic_skip_fwd.xml",
            "src/main/res/drawable/ic_skip_fwd.xml");
        String backPath = firstPath(back);
        String fwdPath = firstPath(fwd);
        assertTrue("ic_skip_back tip should point left (L7,6)", SkipControls.isRewindArrow(backPath));
        assertTrue("ic_skip_fwd tip should point right (L17,6)", SkipControls.isForwardArrow(fwdPath));
        assertFalse("rewind icon must not auto-mirror", SkipControls.autoMirrored(back));
        assertFalse("forward icon must not auto-mirror", SkipControls.autoMirrored(fwd));
        assertTrue(back.contains("android:autoMirrored=\"false\""));
        assertTrue(fwd.contains("android:autoMirrored=\"false\""));
    }

    @Test public void playerBindsLeftAndRightToMatchingSeek() throws Exception {
        String src = read(
            "app/src/main/java/org/movinite/app/PlayerActivity.java",
            "src/main/java/org/movinite/app/PlayerActivity.java");
        assertTrue(src.contains("btnBack10.setOnClickListener(v -> seekBy(SkipControls.LEFT_MS))"));
        assertTrue(src.contains("btnFwd10.setOnClickListener(v -> seekBy(SkipControls.RIGHT_MS))"));
        assertTrue(src.contains("seekBy(SkipControls.LEFT_MS, true)"));
        assertTrue(src.contains("seekBy(SkipControls.RIGHT_MS, true)"));
    }

    private static String firstPath(String vectorXml) {
        Matcher m = Pattern.compile("android:pathData=\"([^\"]+)\"").matcher(vectorXml);
        if (!m.find()) fail("no pathData");
        return m.group(1);
    }

    private static String read(String... rels) throws Exception {
        Path dir = Paths.get("").toAbsolutePath();
        for (int i = 0; i < 6 && dir != null; i++) {
            for (String rel : rels) {
                Path p = dir.resolve(rel);
                if (Files.exists(p)) return new String(Files.readAllBytes(p), StandardCharsets.UTF_8);
            }
            dir = dir.getParent();
        }
        Path cwd = Paths.get(System.getProperty("user.dir", ".")).toAbsolutePath();
        for (String rel : rels) {
            Path p = cwd.resolve(rel);
            if (Files.exists(p)) return new String(Files.readAllBytes(p), StandardCharsets.UTF_8);
        }
        fail("missing " + rels[0] + " from " + cwd);
        return "";
    }
}
