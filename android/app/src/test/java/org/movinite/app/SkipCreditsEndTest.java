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

/** 2.10.8: Skip Credits with no next item goes to the end of the title instead of doing nothing. */
public class SkipCreditsEndTest {
    @Test public void withANextItemSkipCreditsShowsUpNext() {
        assertEquals(SkipControls.CREDITS_UP_NEXT, SkipControls.creditsAction(true, 7_200_000L));
        assertEquals(SkipControls.CREDITS_UP_NEXT, SkipControls.creditsAction(true, 0L));
    }

    @Test public void withoutANextItemItSeeksToTheEnd() {
        assertEquals(SkipControls.CREDITS_SEEK_END, SkipControls.creditsAction(false, 7_200_000L));
        assertEquals(7_200_000L - 400L, SkipControls.endSeekMs(7_200_000L));
    }

    @Test public void anUnknownLengthFinishesThePlayer() {
        assertEquals(SkipControls.CREDITS_FINISH, SkipControls.creditsAction(false, 0L));
        assertEquals(SkipControls.CREDITS_FINISH, SkipControls.creditsAction(false, 300L));
        assertEquals(0L, SkipControls.endSeekMs(0L));
        assertEquals(0L, SkipControls.endSeekMs(300L));
    }

    @Test public void theGapMatchesTheWebPlayer() {
        assertEquals(400L, SkipControls.END_GAP_MS);   // web: duration - 0.4
    }

    @Test public void playerUsesTheHelperAndShowsTheButtonOnAFilm() throws Exception {
        String src = read("app/src/main/java/org/movinite/app/PlayerActivity.java",
            "src/main/java/org/movinite/app/PlayerActivity.java");
        int at = src.indexOf("private void skipCredits()");
        assertTrue(at > 0);
        String body = src.substring(at, src.indexOf("private boolean itemHasNext()", at));
        assertTrue(body.contains("SkipControls.creditsAction(itemHasNext()"));
        assertTrue(body.contains("seekToTitle(SkipControls.endSeekMs("));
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
