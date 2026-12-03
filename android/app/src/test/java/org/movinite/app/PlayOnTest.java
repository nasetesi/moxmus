package org.movinite.app;

import static org.junit.Assert.*;

import org.json.JSONObject;
import org.junit.Test;

import java.util.List;

public class PlayOnTest {
    @Test public void listenBodyCarriesDeviceAndNothingPlaying() throws Exception {
        JSONObject b = PlayOn.listenBody("dev-1", "Test TV", "tv", "2.10.0", null);
        assertEquals("dev-1", b.getString("device"));
        assertEquals("Test TV", b.getString("name"));
        assertEquals("tv", b.getString("kind"));
        assertEquals(PlayOn.WAIT_S, b.getInt("wait_s"));
        assertTrue(b.isNull("playing"));
    }

    @Test public void listenBodyCarriesWhatIsPlaying() throws Exception {
        JSONObject p = PlayOn.listenBody("d", "n", "tv", "v", new PlayOn.Now(7, 61.5, true)).getJSONObject("playing");
        assertEquals(7, p.getLong("item_id"));
        assertEquals(61.5, p.getDouble("position_s"), 0.001);
        assertTrue(p.getBoolean("paused"));
    }

    @Test public void noCommand() {
        assertNull(PlayOn.parseCommand("{\"command\": null}"));
        assertNull(PlayOn.parseCommand("{}"));
        assertNull(PlayOn.parseCommand(""));
        assertNull(PlayOn.parseCommand(null));
        assertNull(PlayOn.parseCommand("not json"));
        assertNull(PlayOn.parseCommand("{\"command\": {\"action\": \"play\", \"item_id\": 3}}"));   // no id
    }

    @Test public void playCommand() {
        PlayOn.Command c = PlayOn.parseCommand("{\"command\": {\"id\": \"abc\", \"action\": \"play\", \"item_id\": 123,"
            + " \"start_s\": 3605.2, \"from_start\": false, \"audio\": 1, \"sub\": \"e3\", \"from\": \"Pixel\\n8\"}}");
        assertNotNull(c);
        assertTrue(c.isPlay());
        assertEquals("abc", c.id);
        assertEquals(123, c.itemId);
        assertEquals(3605.2, c.startS, 0.001);
        assertFalse(c.fromStart);
        assertEquals(1, c.audio);
        assertEquals("e3", c.sub);
        assertEquals("Pixel 8", c.from);
    }

    @Test public void commandDefaults() {
        PlayOn.Command c = PlayOn.parseCommand("{\"command\": {\"id\": \"x\", \"action\": \"play\", \"item_id\": 5, \"start_s\": -4}}");
        assertEquals(0, c.startS, 0.0);
        assertTrue(c.fromStart);
        assertEquals("another device", c.from);
    }

    @Test public void unknownActionIsNotPlay() {
        assertFalse(PlayOn.parseCommand("{\"command\": {\"id\": \"x\", \"action\": \"pause\", \"item_id\": 5}}").isPlay());
        assertFalse(PlayOn.parseCommand("{\"command\": {\"id\": \"x\", \"action\": \"play\"}}").isPlay());
    }

    @Test public void targetsSkipSelfOfflineAndBroken() {
        List<PlayOn.Target> t = PlayOn.parseTargets("{\"targets\": [{\"device\": \"me\", \"name\": \"Phone\"},"
            + "{\"device\": \"a\", \"name\": \"Test TV\", \"kind\": \"tv\", \"online\": true},"
            + "{\"device\": \"b\", \"name\": \"Den\", \"online\": false}, {\"name\": \"no id\"}, 4,"
            + "{\"device\": \"c\", \"name\": \"  \"}]}", "me");
        assertEquals(2, t.size());
        assertEquals("a", t.get(0).device);
        assertEquals("Test TV", t.get(0).name);
        assertEquals("TV", t.get(1).name);
        assertTrue(PlayOn.parseTargets("nope", "me").isEmpty());
        assertTrue(PlayOn.parseTargets(null, "me").isEmpty());
    }

    @Test public void sendBody() throws Exception {
        JSONObject b = PlayOn.sendBody("a", 9, 120.5, 2, null, "Phone");
        assertEquals("a", b.getString("target"));
        assertEquals("play", b.getString("action"));
        assertEquals(9, b.getLong("item_id"));
        assertEquals(120.5, b.getDouble("start_s"), 0.001);
        assertFalse(b.getBoolean("from_start"));
        assertEquals("", b.getString("sub"));
        assertTrue(PlayOn.sendBody("a", 9, 0, 0, "", "Phone").getBoolean("from_start"));
    }

    @Test public void ackBody() throws Exception {
        assertEquals("playing", PlayOn.ackBody("i", true, "").getString("state"));
        JSONObject f = PlayOn.ackBody("i", false, new String(new char[500]).replace('\0', 'x'));
        assertEquals("failed", f.getString("state"));
        assertEquals(200, f.getString("detail").length());
    }

    @Test public void outcomes() {
        assertEquals(PlayOn.PENDING, PlayOn.outcome("{\"state\": \"queued\"}"));
        assertEquals(PlayOn.PENDING, PlayOn.outcome("{\"state\": \"delivered\"}"));
        assertEquals(PlayOn.PLAYING, PlayOn.outcome("{\"state\": \"playing\"}"));
        assertEquals(PlayOn.FAILED, PlayOn.outcome("{\"state\": \"failed\"}"));
        assertEquals(PlayOn.FAILED, PlayOn.outcome("{\"state\": \"expired\"}"));
        assertEquals(PlayOn.PENDING, PlayOn.outcome("garbage"));
        assertEquals("Test TV: No such title", PlayOn.failText("{\"state\":\"failed\",\"detail\":\"No such title\"}", "Test TV"));
        assertEquals("Test TV did not start it", PlayOn.failText("{\"state\":\"expired\"}", "Test TV"));
    }

    @Test public void retryTiming() {
        assertEquals(PlayOn.STOP, PlayOn.retryMs(401, 1));
        assertEquals(PlayOn.STOP, PlayOn.retryMs(403, 1));
        assertEquals(600_000L, PlayOn.retryMs(404, 1));
        assertEquals(2000L, PlayOn.retryMs(0, 1));
        assertEquals(4000L, PlayOn.retryMs(502, 2));
        assertEquals(60_000L, PlayOn.retryMs(0, 50));
        assertTrue(PlayOn.LISTEN_READ_MS > PlayOn.WAIT_S * 1000);
    }

    @Test public void names() {
        assertEquals("TV", PlayOn.cleanName(null, "TV"));
        assertEquals("A B", PlayOn.cleanName("  A \t\n B ", "TV"));
        assertEquals(40, PlayOn.cleanName(new String(new char[90]).replace('\0', 'n'), "TV").length());
    }
}
