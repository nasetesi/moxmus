package org.movinite.app;

import static org.junit.Assert.*;

import org.junit.Test;

public class TvSettingsTest {
    @Test public void hostOfHttpsDefaultPort() {
        assertEquals("movies.example.com", TvSettings.hostOf("https://movies.example.com"));
        assertEquals("movies.example.com", TvSettings.hostOf("https://movies.example.com/"));
        assertEquals("movies.example.com", TvSettings.hostOf("https://movies.example.com/foo"));
    }

    @Test public void hostOfLanPort() {
        assertEquals("192.0.2.10:8099", TvSettings.hostOf("http://192.0.2.10:8099"));
        assertEquals("192.0.2.10", TvSettings.hostOf("http://192.0.2.10:80"));
    }

    @Test public void hostOfEmpty() {
        assertEquals("", TvSettings.hostOf(null));
        assertEquals("", TvSettings.hostOf(""));
        assertEquals("", TvSettings.hostOf("not a url"));
    }

    @Test public void userLabelPrefersUsernameThenBoth() {
        assertEquals("alex1", TvSettings.userLabel(null, "alex1"));
        assertEquals("alex1", TvSettings.userLabel("alex1", "alex1"));
        assertEquals("Alex (alex1)", TvSettings.userLabel("Alex", "alex1"));
        assertEquals("Signed in", TvSettings.userLabel("  ", null));
    }

    @Test public void serverLabelJoinsNameAndHost() {
        assertEquals("Movinite  ·  movies.example.com", TvSettings.serverLabel(null, "movies.example.com"));
        assertEquals("Home  ·  movies.example.com", TvSettings.serverLabel("Home", "movies.example.com"));
        assertEquals("Movinite", TvSettings.serverLabel("", ""));
        assertEquals("movies.example.com", TvSettings.serverLabel("movies.example.com", "movies.example.com"));
    }

    @Test public void versionLabelIncludesBuild() {
        assertEquals("2.4.9  (build 17)", TvSettings.versionLabel("2.4.9", 17));
        assertEquals("?  (build 0)", TvSettings.versionLabel(null, 0));
    }

    @Test public void hideTvHashDropsAdminAndExtraChrome() {
        assertTrue(TvSettings.hideTvHash("#/settings"));
        assertTrue(TvSettings.hideTvHash("#/settings/sounds"));
        assertTrue(TvSettings.hideTvHash("#/settings/system"));
        assertTrue(TvSettings.hideTvHash("#/downloads"));
        assertTrue(TvSettings.hideTvHash("#/activity"));
        assertTrue(TvSettings.hideTvHash("#/mylist"));
        assertTrue(TvSettings.hideTvHash("#/invites"));
        assertTrue(TvSettings.hideTvHash("https://movies.example.com/#/status"));
        assertFalse(TvSettings.hideTvHash("#/home"));
        assertFalse(TvSettings.hideTvHash("#/search"));
        assertFalse(TvSettings.hideTvHash("#/search/fix"));
        assertFalse(TvSettings.hideTvHash("#/libraries"));
        assertFalse(TvSettings.hideTvHash("#/library/3"));
        assertFalse(TvSettings.hideTvHash("#/item/12"));
        assertFalse(TvSettings.hideTvHash("#/pair/ABCD"));
        assertFalse(TvSettings.hideTvHash("#/invite/token"));
        assertFalse(TvSettings.hideTvHash("#/"));
        assertFalse(TvSettings.hideTvHash(null));
    }
}
