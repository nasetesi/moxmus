package org.movinite.app;

import static org.junit.Assert.*;

import org.json.JSONObject;
import org.junit.Test;

public class SettingsHandoffTest {
    @Test public void startBodyHasDeviceId() throws Exception {
        JSONObject o = SettingsHandoff.startBody("abc");
        assertEquals("abc", o.getString("device_id"));
        assertEquals("", SettingsHandoff.startBody(null).getString("device_id"));
    }

    @Test public void parseCodeAndExpiry() throws Exception {
        JSONObject r = new JSONObject("{\"code\":\"9f2a1c\",\"expires_in\":90}");
        assertEquals("9f2a1c", SettingsHandoff.parseCode(r));
        assertEquals(90, SettingsHandoff.parseExpiresIn(r));
        assertNull(SettingsHandoff.parseCode(new JSONObject("{}")));
        assertNull(SettingsHandoff.parseCode(null));
        assertEquals(0, SettingsHandoff.parseExpiresIn(null));
    }

    @Test public void deviceIdFormat() {
        String id = SettingsHandoff.newDeviceId();
        assertTrue(SettingsHandoff.isDeviceId(id));
        assertEquals(32, id.length());
        assertTrue(SettingsHandoff.isDeviceId("AbC_12-xy"));
        assertFalse(SettingsHandoff.isDeviceId("ABC"));
        assertFalse(SettingsHandoff.isDeviceId(""));
        assertFalse(SettingsHandoff.isDeviceId(null));
        String hex = SettingsHandoff.toHex(new byte[] { 0x00, (byte) 0xff, 0x10 });
        assertEquals("00ff10", hex);
        assertEquals("deadbeefdeadbeefdeadbeefdeadbeef", SettingsHandoff.readDeviceId("deadbeefdeadbeefdeadbeefdeadbeef"));
        assertNull(SettingsHandoff.readDeviceId("no"));
    }

    @Test public void deviceIdAuthoritiesMatchSettingsPackages() {
        String[] a = SettingsHandoff.deviceIdAuthorities();
        assertEquals("com.tukuia.movinite.admin.deviceid", a[0]);
        assertEquals("org.movinite.admin.deviceid", a[1]);
        assertEquals("content://com.tukuia.movinite.admin.deviceid/id",
                SettingsHandoff.deviceIdUriString(a[0]));
        assertEquals("content://org.movinite.admin.deviceid/id",
                SettingsHandoff.deviceIdUriString(a[1]));
    }
}
