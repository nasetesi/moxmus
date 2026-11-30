package org.movinite.app;

import org.json.JSONObject;
import org.junit.Test;

import static org.junit.Assert.*;

public class WaitingForPlaybackTest {
    @Test
    public void flagOnGrant() throws Exception {
        JSONObject g = new JSONObject().put("state", "preparing").put("waiting_for_playback", true);
        assertTrue(Offline.waitingForPlayback(g));
    }

    @Test
    public void flagOnJob() throws Exception {
        JSONObject g = new JSONObject().put("state", "preparing")
                .put("job", new JSONObject().put("status", "queued").put("waiting_for_playback", true));
        assertTrue(Offline.waitingForPlayback(g));
    }

    @Test
    public void legacyStateName() throws Exception {
        JSONObject g = new JSONObject().put("state", "waiting_for_playback");
        assertTrue(Offline.waitingForPlayback(g));
    }

    @Test
    public void plainPreparingIsNotWaiting() throws Exception {
        JSONObject g = new JSONObject().put("state", "preparing")
                .put("job", new JSONObject().put("status", "queued"));
        assertFalse(Offline.waitingForPlayback(g));
    }

    @Test
    public void readyIsNotWaiting() throws Exception {
        assertFalse(Offline.waitingForPlayback(new JSONObject().put("state", "ready")));
        assertFalse(Offline.waitingForPlayback(null));
    }
}
