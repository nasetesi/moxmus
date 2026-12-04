package org.movinite.app;

import static org.junit.Assert.*;

import org.junit.Test;

public class SettingsAppTest {
    @Test public void packagesAreSeparateFromThePlayer() {
        String[] pkgs = SettingsApp.packages();
        assertEquals("com.tukuia.movinite.admin", pkgs[0]);
        assertEquals("org.moxmus.admin", pkgs[1]);   // 2.10.4: public MOXMUS Settings 1.0.6
        assertEquals("org.movinite.admin", pkgs[2]);
        assertEquals(3, pkgs.length);
        for (String p : pkgs) {
            assertFalse(p.equals("com.tukuia.mediaserver"));
            assertFalse(p.equals("org.movinite.app"));
            assertFalse(p.equals("org.moxmus.app"));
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
        assertTrue(SettingsApp.notInstalledMessage("setup").contains("MOXMUS Settings"));
        assertTrue(SettingsApp.notInstalledMessage("share").contains("MOXMUS Settings"));
        assertTrue(SettingsApp.notInstalledMessage("home").contains("MOXMUS Settings"));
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
