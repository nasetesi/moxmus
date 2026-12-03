package org.movinite.app;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class LanRouteTest {
    @Test public void takesAPrivateAddress() {
        assertEquals("http://192.168.1.20:8099",
            LanRoute.accept("{\"same\":true,\"url\":\"http://192.168.1.20:8099/\"}"));
        assertEquals("http://10.0.0.5", LanRoute.accept("{\"same\":true,\"url\":\"http://10.0.0.5\"}"));
        assertEquals("https://172.20.1.2:8443", LanRoute.accept("{\"same\":true,\"url\":\"https://172.20.1.2:8443\"}"));
    }

    @Test public void ignoresNotSame() {
        assertNull(LanRoute.accept("{\"same\":false}"));
        assertNull(LanRoute.accept("{\"same\":false,\"url\":\"http://192.168.1.2:8099\"}"));
        assertNull(LanRoute.accept("{}"));
        assertNull(LanRoute.accept(""));
        assertNull(LanRoute.accept(null));
        assertNull(LanRoute.accept("not json"));
    }

    @Test public void refusesAnythingThatIsNotAPlainPrivateAddress() {
        assertNull(LanRoute.clean("http://8.8.8.8:8099"));
        assertNull(LanRoute.clean("http://example.com:8099"));
        assertNull(LanRoute.clean("http://172.32.0.1"));
        assertNull(LanRoute.clean("http://192.168.1.2:8099/path"));
        assertNull(LanRoute.clean("http://user@192.168.1.2:8099"));
        assertNull(LanRoute.clean("http://192.168.1.2:8099?x=1"));
        assertNull(LanRoute.clean("http://192.168.1.2:99999"));
        assertNull(LanRoute.clean("http://192.168.1.2:abc"));
        assertNull(LanRoute.clean("ftp://192.168.1.2"));
        assertNull(LanRoute.clean("http://192.168.1.999"));
        assertNull(LanRoute.clean("http://"));
        assertNull(LanRoute.clean(null));
    }

    @Test public void privateRanges() {
        assertTrue(LanRoute.isPrivateV4("10.255.0.1"));
        assertTrue(LanRoute.isPrivateV4("172.16.0.1"));
        assertTrue(LanRoute.isPrivateV4("172.31.255.255"));
        assertTrue(LanRoute.isPrivateV4("192.168.0.1"));
        assertFalse(LanRoute.isPrivateV4("172.15.0.1"));
        assertFalse(LanRoute.isPrivateV4("192.169.0.1"));
        assertFalse(LanRoute.isPrivateV4("127.0.0.1"));
        assertFalse(LanRoute.isPrivateV4("1.2.3"));
        assertFalse(LanRoute.isPrivateV4(null));
    }
}
