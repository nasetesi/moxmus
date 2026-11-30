package org.movinite.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import org.json.JSONObject;
import org.junit.Test;

public class PlayerChromeTest {
    @Test public void fmtPadsMinutesAndShowsHours() {
        assertEquals("0:00", PlayerChrome.fmt(0));
        assertEquals("1:02", PlayerChrome.fmt(62_000));
        assertEquals("1:02:03", PlayerChrome.fmt(3_723_000));
    }

    @Test public void remainingIsSignedAndEmptyWhenUnknown() {
        assertEquals("", PlayerChrome.remaining(10_000, 0));
        assertEquals("", PlayerChrome.remaining(10_000, -1));
        assertEquals("-2:22:06", PlayerChrome.remaining(5_000, 5_000 + 8_526_000));
        assertEquals("-0:00", PlayerChrome.remaining(90_000, 90_000));
        assertEquals("-0:00", PlayerChrome.remaining(120_000, 90_000));
        assertEquals("-1:30", PlayerChrome.remaining(0, 90_000));
    }

    @Test public void runtimeAndMetaLine() {
        assertEquals("", PlayerChrome.runtimeLabel(0));
        assertEquals("42 min", PlayerChrome.runtimeLabel(42 * 60));
        assertEquals("1 hr", PlayerChrome.runtimeLabel(60 * 60));
        assertEquals("2 hr 28 min", PlayerChrome.runtimeLabel((2 * 60 + 28) * 60));
        assertEquals("2024  ·  2 hr 28 min", PlayerChrome.metaLine(2024, (2 * 60 + 28) * 60));
        assertEquals("2024", PlayerChrome.metaLine(2024, 0));
        assertEquals("42 min", PlayerChrome.metaLine(0, 42 * 60));
        assertEquals("", PlayerChrome.metaLine(0, 0));
    }

    @Test public void qualityBadgeFromMode() {
        assertEquals("", PlayerChrome.qualityBadge(null));
        assertEquals("", PlayerChrome.qualityBadge(""));
        assertEquals("Direct", PlayerChrome.qualityBadge("direct"));
        assertEquals("Direct", PlayerChrome.qualityBadge("remux"));
        assertEquals("2K", PlayerChrome.qualityBadge("1440p.hevc"));
        assertEquals("4K", PlayerChrome.qualityBadge("2160p"));
        assertEquals("1080p", PlayerChrome.qualityBadge("1080p.hevc"));
        assertEquals("720p", PlayerChrome.qualityBadge("720p"));
    }

    @Test public void displayTitleDropsMovieYear() throws Exception {
        JSONObject movie = new JSONObject().put("kind", "movie").put("title", "Sample Movie").put("year", 2024);
        assertEquals("Sample Movie", PlayerChrome.displayTitle(movie));
        JSONObject ep = new JSONObject().put("kind", "episode").put("show", "Sample Show")
            .put("season", 1).put("episode", 3).put("title", "The One");
        assertEquals("Sample Show · S1E3 · The One", PlayerChrome.displayTitle(ep));
    }

    @Test public void speedStepsAndLabels() {
        assertEquals(1f, PlayerChrome.sanitizeSpeed(1f), 0);
        assertEquals(1.25f, PlayerChrome.sanitizeSpeed(1.25f), 0);
        assertEquals(1f, PlayerChrome.sanitizeSpeed(Float.NaN), 0);
        assertEquals(0.75f, PlayerChrome.sanitizeSpeed(0.7f), 0);
        assertEquals(2f, PlayerChrome.sanitizeSpeed(2.4f), 0);
        assertEquals("1\u00d7", PlayerChrome.speedLabel(1f));
        assertEquals("1.25\u00d7", PlayerChrome.speedLabel(1.25f));
        assertEquals("2\u00d7", PlayerChrome.speedLabel(2f));
        assertEquals(5, PlayerChrome.SPEEDS.length);
    }
}
