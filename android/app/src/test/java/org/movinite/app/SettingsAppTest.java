package org.movinite.app;

import static org.junit.Assert.*;

import org.junit.Test;

public class SettingsAppTest {
    @Test public void packagesAreSeparateFromThePlayer() {
        String[] pkgs = SettingsApp.packages();
        assertEquals("com.tukuia.movinite.admin", pkgs[0]);
        assertEquals("org.movinite.admin", pkgs[1]);
        for (String p : pkgs) {
            assertFalse(p.equals("com.tukuia.mediaserver"));
            assertFalse(p.equals("org.movinite.app"));
        }
    }

    @Test public void normalizeDestination() {
        assertEquals("home", SettingsApp.normalizeDestination(null));
        assertEquals("home", SettingsApp.normalizeDestination("nope"));
        assertEquals("setup", SettingsApp.normalizeDestination("SETUP"));
        assertEquals("share", SettingsApp.normalizeDestination("share"));
        assertEquals("account", SettingsApp.normalizeDestination("account"));
        assertEquals("home", SettingsApp.normalizeDestination("home"));
    }

    @Test public void notInstalledMessagesMentionTheSettingsApp() {
        assertTrue(SettingsApp.notInstalledMessage("setup").contains("Movinite Settings"));
        assertTrue(SettingsApp.notInstalledMessage("share").contains("Movinite Settings"));
        assertTrue(SettingsApp.notInstalledMessage("home").contains("Movinite Settings"));
    }

    @Test public void actionContract() {
        assertEquals("org.movinite.admin.OPEN", SettingsApp.ACTION);
        assertEquals("destination", SettingsApp.EXTRA_DESTINATION);
        assertEquals("server", SettingsApp.EXTRA_SERVER);
        assertEquals("code", SettingsApp.EXTRA_CODE);
    }

    @Test public void extrasMapSkipsEmptyCode() {
        java.util.Map<String, String> m = SettingsApp.extrasMap("home", "https://movies.example.com", null);
        assertEquals("home", m.get(SettingsApp.EXTRA_DESTINATION));
        assertEquals("https://movies.example.com", m.get(SettingsApp.EXTRA_SERVER));
        assertFalse(m.containsKey(SettingsApp.EXTRA_CODE));
        m = SettingsApp.extrasMap("share", "https://movies.example.com", "abc123");
        assertEquals("share", m.get(SettingsApp.EXTRA_DESTINATION));
        assertEquals("abc123", m.get(SettingsApp.EXTRA_CODE));
    }
}
