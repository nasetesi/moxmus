package org.movinite.app;

import org.json.JSONObject;
import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.*;

/** 2.5.0: the pure parts of Forgot password / choose-a-new-password. */
public class PasswordApiTest {
    @Test
    public void codeIsNormalisedToEightCharacters() {
        assertEquals("ABCD2345", PasswordApi.normalizeCode("abcd-2345"));
        assertEquals("ABCD2345", PasswordApi.normalizeCode(" ab cd 23 45 "));
        assertEquals("", PasswordApi.normalizeCode("ABCD-234"));       // too short
        assertEquals("", PasswordApi.normalizeCode("ABCD-23456"));     // too long
        assertEquals("", PasswordApi.normalizeCode(null));
        assertEquals("", PasswordApi.normalizeCode(""));
    }

    @Test
    public void codeIsShownWithADash() {
        assertEquals("ABCD-2345", PasswordApi.displayCode("abcd2345"));
        assertEquals("zz", PasswordApi.displayCode("zz"));
    }

    @Test
    public void errorTextComesFromDetail() throws Exception {
        assertEquals("Too many tries", PasswordApi.detailOf(new JSONObject("{\"detail\":\"Too many tries\"}")));
        assertEquals("Needs a new password", PasswordApi.detailOf(new JSONObject("{\"detail\":\"Needs a new password\",\"code\":\"must_change_pw\"}")));
        assertEquals("Nested", PasswordApi.detailOf(new JSONObject("{\"detail\":{\"message\":\"Nested\",\"code\":\"x\"}}")));
        assertNull(PasswordApi.detailOf(new JSONObject("{\"detail\":\"\"}")));
        assertNull(PasswordApi.detailOf(new JSONObject("{}")));
        assertNull(PasswordApi.detailOf(null));
    }

    @Test
    public void machineCodeIsRead() throws Exception {
        assertEquals("must_change_pw", PasswordApi.codeOf(new JSONObject("{\"detail\":\"x\",\"code\":\"must_change_pw\"}")));
        assertEquals("y", PasswordApi.codeOf(new JSONObject("{\"detail\":{\"message\":\"x\",\"code\":\"y\"}}")));
        assertNull(PasswordApi.codeOf(new JSONObject("{\"detail\":\"x\"}")));
    }

    @Test
    public void mustChangePasswordFlag() throws Exception {
        assertTrue(PasswordApi.mustChangePw(new JSONObject("{\"username\":\"alice\",\"must_change_pw\":true}")));
        assertFalse(PasswordApi.mustChangePw(new JSONObject("{\"username\":\"alice\",\"must_change_pw\":false}")));
        assertFalse(PasswordApi.mustChangePw(new JSONObject("{\"username\":\"alice\"}")));
        assertFalse(PasswordApi.mustChangePw(null));
    }

    @Test
    public void sessionCookieIsPickedFromSetCookieLines() {
        List<String> c = new ArrayList<>(Arrays.asList("other=1; Path=/", "ms_session=FAKE123; HttpOnly; Path=/; SameSite=Lax"));
        assertEquals("ms_session=FAKE123", PasswordApi.sessionCookie(c));
        assertNull(PasswordApi.sessionCookie(new ArrayList<>(Arrays.asList("other=1"))));
        assertNull(PasswordApi.sessionCookie(new ArrayList<>(Arrays.asList("ms_session=; Max-Age=0"))));
    }

    @Test
    public void messagePrefersNetworkThenServerText() {
        PasswordApi.Result r = new PasswordApi.Result();
        r.netError = "offline";
        assertEquals("offline", PasswordApi.message(r));
        r = new PasswordApi.Result();
        r.status = 400; r.detail = "That code has expired";
        assertEquals("That code has expired", PasswordApi.message(r));
        r = new PasswordApi.Result();
        r.status = 429;
        assertTrue(PasswordApi.message(r).startsWith("Too many"));
        r = new PasswordApi.Result();
        r.status = 500;
        assertEquals("The server answered HTTP 500", PasswordApi.message(r));
    }
}
