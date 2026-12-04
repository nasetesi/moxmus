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
        assertEquals("org.moxmus.admin.deviceid", a[1]);   // 2.10.4: public MOXMUS Settings 1.0.6
        assertEquals("org.movinite.admin.deviceid", a[2]);
        assertEquals(3, a.length);
        assertEquals("content://com.tukuia.movinite.admin.deviceid/id",
                SettingsHandoff.deviceIdUriString(a[0]));
        assertEquals("content://org.moxmus.admin.deviceid/id",
                SettingsHandoff.deviceIdUriString(a[1]));
        assertEquals("content://org.movinite.admin.deviceid/id",
                SettingsHandoff.deviceIdUriString(a[2]));
    }

    /** 2.10.4: the manifest must let Android 11+ see each Settings package, its OPEN action and its provider. */
    @Test public void manifestQueriesEverySettingsPackage() throws Exception {
        java.io.File f = new java.io.File("src/main/AndroidManifest.xml");
        if (!f.isFile()) f = new java.io.File("app/src/main/AndroidManifest.xml");
        assertTrue("manifest not found", f.isFile());
        String xml = new String(java.nio.file.Files.readAllBytes(f.toPath()), "UTF-8");
        int q = xml.indexOf("<queries>");
        int qe = xml.indexOf("</queries>");
        assertTrue("<queries> missing", q >= 0 && qe > q);
        String queries = xml.substring(q, qe);
        for (String pkg : SettingsApp.packages()) {
            assertTrue("queries missing package " + pkg, queries.contains("<package android:name=\"" + pkg + "\" />"));
        }
        for (String a : SettingsHandoff.deviceIdAuthorities()) {
            assertTrue("queries missing provider " + a, queries.contains("<provider android:authorities=\"" + a + "\" />"));
        }
        assertTrue(queries.contains("<action android:name=\"" + SettingsApp.ACTION + "\" />"));
    }
}
