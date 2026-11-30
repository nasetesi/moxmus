package org.movinite.app;

import static org.junit.Assert.*;

import org.junit.Test;

public class PhoneSettingsTest {
    @Test public void appAndServerVersionsAreSeparate() {
        assertEquals("App  2.8.0  (build 30)", PhoneSettings.appVersionLabel("2.8.0", 30));
        assertEquals("App  ?  (build 0)", PhoneSettings.appVersionLabel(null, 0));
        assertEquals("Server  2.7.3", PhoneSettings.serverVersionLabel("2.7.3"));
        assertEquals("Server  —", PhoneSettings.serverVersionLabel(null));
        assertEquals("Server  —", PhoneSettings.serverVersionLabel("  "));
    }

    @Test public void hidePhoneHashDropsAdminSettingsKeepsPlayerRoutes() {
        assertTrue(PhoneSettings.hidePhoneHash("#/settings"));
        assertTrue(PhoneSettings.hidePhoneHash("#/settings/sounds"));
        assertTrue(PhoneSettings.hidePhoneHash("#/settings/account"));
        assertTrue(PhoneSettings.hidePhoneHash("#/settings/system"));
        assertTrue(PhoneSettings.hidePhoneHash("#/add-share"));
        assertTrue(PhoneSettings.hidePhoneHash("https://movies.example.com/#/add-share/abc"));
        assertTrue(PhoneSettings.hidePhoneHash("#/activity"));
        assertTrue(PhoneSettings.hidePhoneHash("#/status"));
        assertTrue(PhoneSettings.hidePhoneHash("#/invites"));
        assertFalse(PhoneSettings.hidePhoneHash("#/home"));
        assertFalse(PhoneSettings.hidePhoneHash("#/search"));
        assertFalse(PhoneSettings.hidePhoneHash("#/libraries"));
        assertFalse(PhoneSettings.hidePhoneHash("#/library/3"));
        assertFalse(PhoneSettings.hidePhoneHash("#/item/12"));
        assertFalse(PhoneSettings.hidePhoneHash("#/downloads"));
        assertFalse(PhoneSettings.hidePhoneHash("#/mylist"));
        assertFalse(PhoneSettings.hidePhoneHash("#/pair/ABCD"));
        assertFalse(PhoneSettings.hidePhoneHash("#/invite/token"));
        assertFalse(PhoneSettings.hidePhoneHash("#/"));
        assertFalse(PhoneSettings.hidePhoneHash(null));
    }

    @Test public void accountAndShareHashHelpers() {
        assertTrue(PhoneSettings.isAccountHash("#/settings"));
        assertTrue(PhoneSettings.isAccountHash("#/settings/account"));
        assertFalse(PhoneSettings.isAccountHash("#/downloads"));
        assertTrue(PhoneSettings.isShareHandOff("#/add-share"));
        assertFalse(PhoneSettings.isShareHandOff("#/settings"));
    }

    @Test public void labelsReuseTvHelpers() {
        assertEquals("Alex (alex1)", PhoneSettings.userLabel("Alex", "alex1"));
        assertEquals("Movinite  ·  movies.example.com", PhoneSettings.serverLabel(null, "movies.example.com"));
        assertEquals("movies.example.com", PhoneSettings.hostOf("https://movies.example.com/"));
    }
}
