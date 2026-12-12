package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

import org.junit.Test;

/** 2.10.8: Skip Credits with no next item ends the title instead of doing nothing (2.10.9: without a seek). */
public class SkipCreditsEndTest {
    @Test public void withANextItemSkipCreditsShowsUpNext() {
        assertEquals(SkipControls.CREDITS_UP_NEXT, SkipControls.creditsAction(true));
    }

    @Test public void withoutANextItemTheTitleEnds() {
        assertEquals(SkipControls.CREDITS_END_TITLE, SkipControls.creditsAction(false));
    }

    /** 2.10.9 (MS-117): ending the title must not seek; the seek opened a stream at the last segment. */
    @Test public void endingTheTitleDoesNotSeek() throws Exception {
        String src = read("app/src/main/java/org/movinite/app/PlayerActivity.java",
            "src/main/java/org/movinite/app/PlayerActivity.java");
        int at = src.indexOf("private void skipCredits()");
        assertTrue(at > 0);
        String body = src.substring(at, src.indexOf("private boolean itemHasNext()", at));
        assertTrue(body.contains("SkipControls.creditsAction(itemHasNext())"));
        assertTrue(body.contains("endTitle();"));
        assertFalse(body.contains("seekTo"));
        assertTrue(body.contains("saveProgress(true)"));
    }

    @Test public void playerShowsTheButtonOnAFilm() throws Exception {
        String src = read("app/src/main/java/org/movinite/app/PlayerActivity.java",
            "src/main/java/org/movinite/app/PlayerActivity.java");
        // the button no longer needs a next item
        assertFalse(src.contains("inCredits && itemHasNext() ? View.VISIBLE"));
        assertTrue(src.contains("inCredits && !skippedCredits ? View.VISIBLE"));
        // auto-skip fires once, not on every tick
        assertTrue(src.contains("autoSkipCredits && !shownUpNext && !skippedCredits"));
    }

    @Test public void phoneAndTvShareThePlayerAndTheButton() throws Exception {
        String phone = read("app/src/main/res/layout/activity_player.xml", "src/main/res/layout/activity_player.xml");
        String tv = read("app/src/main/res/layout-television/activity_player.xml",
            "src/main/res/layout-television/activity_player.xml");
        assertTrue(phone.contains("@+id/btn_credits"));
        assertTrue(tv.contains("@+id/btn_credits"));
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
        fail("missing " + rels[0]);
        return "";
    }
}
