package org.movinite.admin

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.movinite.admin.data.*

class DeviceIdsTest {
    @Test fun format() {
        val id = DeviceIds.newId { it.fill(0xab.toByte()) }
        assertEquals("abababababababababababababababab", id)
        assertTrue(DeviceIds.isValid(id))
        assertTrue(DeviceIds.isValid("AbC_12-xy"))
        assertFalse(DeviceIds.isValid("ABC"))  // too short
        assertFalse(DeviceIds.isValid(null))
        assertFalse(DeviceIds.isValid("ab"))
        assertEquals("00ff10", DeviceIds.toHex(byteArrayOf(0x00, 0xff.toByte(), 0x10)))
    }
}

class UrlsTest {
    @Test fun normalizeAndJoin() {
        assertEquals("https://movies.example.com", Urls.normalize("https://movies.example.com/"))
        assertEquals("http://192.0.2.10:8099", Urls.normalize("192.0.2.10:8099"))
        assertEquals("", Urls.normalize("  "))
        assertEquals("https://movies.example.com/api/me", Urls.join("https://movies.example.com/", "/api/me"))
        assertEquals("movies.example.com", Urls.hostOf("https://movies.example.com"))
        assertEquals("192.0.2.10:8099", Urls.hostOf("http://192.0.2.10:8099"))
    }
}

class HandoffTest {
    @Test fun startAndRedeem() {
        val body = Handoff.startBody("deadbeefdeadbeefdeadbeefdeadbeef")
        assertEquals("deadbeefdeadbeefdeadbeefdeadbeef", body.getString("device_id"))
        val start = Handoff.parseStart(JSONObject("""{"code":"K7M2Q9XWBH4T","expires_in":120}"""))
        assertEquals("K7M2Q9XWBH4T", start!!.code)
        assertEquals(120, start.expiresIn)
        assertNull(Handoff.parseStart(JSONObject("{}")))
        val redeem = Handoff.parseRedeem(JSONObject("""{"token":"sess_1","token_days":180,"server_name":"Home","server_version":"2.7.6","user":{"id":1,"username":"alex","is_admin":true,"role":"admin","email":null}}"""))
        assertEquals("sess_1", redeem!!.token)
        assertEquals("alex", redeem.username)
        assertTrue(redeem.isAdmin)
        assertEquals(180, redeem.tokenDays)
        assertEquals("Home", redeem.serverName)
        assertEquals("2.7.6", redeem.serverVersion)
        val byRole = Handoff.parseRedeem(JSONObject("""{"token":"t","user":{"username":"pat","role":"admin"}}"""))
        assertTrue(byRole!!.isAdmin)
        assertFalse(Handoff.isAdminFrom(JSONObject("""{"username":"bob","role":"view","is_admin":false}""")))
        assertTrue(Handoff.isAdminFrom(JSONObject("""{"is_admin":true}""")))
        assertNull(Handoff.parseRedeem(JSONObject("{}")))
        val rb = Handoff.redeemBody("9f2a", "dev", "Phone")
        assertEquals("9f2a", rb.getString("code"))
        assertEquals("dev", rb.getString("device_id"))
        assertEquals("Phone", rb.getString("device_name"))
    }
}

class AdminGateTest {
    @Test fun adminsOnly() {
        assertTrue(AdminGate.allow(true))
        assertFalse(AdminGate.allow(false))
        assertTrue(AdminGate.TITLE.contains("server admins"))
    }
}

class DestinationsTest {
    @Test fun normalizeAndRoutes() {
        assertEquals("home", Destinations.normalize(null))
        assertEquals("setup", Destinations.normalize("SETUP"))
        assertEquals("share", Destinations.normalize("share"))
        assertEquals("account", Destinations.normalize("account"))
        assertEquals("org.movinite.admin.OPEN", Destinations.ACTION)
        assertEquals("setup", Routes.fromDestination("setup"))
        assertEquals("add-share", Routes.fromDestination("share"))
        assertEquals("account", Routes.fromDestination("account"))
        assertEquals("home", Routes.fromDestination("nope"))
    }
}

class PushKindsTest {
    @Test fun parseAndFilter() {
        val ev = PushKinds.parseEvent(JSONObject("""{"id":41,"kind":"peer_down","severity":"warn","title":"Harbor can't be reached","body":"Two missed checks","ts":100}"""))
        assertEquals("peer_down", ev!!.kind)
        assertEquals("Harbor can't be reached", ev.title)
        assertEquals(100L, ev.ts)
        assertEquals(41L, ev.idNum)
        assertEquals("warn", ev.severity)
        val page = PushKinds.parsePage("""{"events":[{"id":5,"kind":"disk_low","title":"Low disk","body":"12 GB left","ts":9}],"cursor":41,"more":true}""")
        assertEquals(1, page.events.size)
        assertEquals("disk_low", page.events[0].kind)
        assertEquals(41L, page.cursor)
        assertTrue(page.more)
        val empty = PushKinds.parsePage("""{"events":[],"cursor":41,"more":false}""")
        assertTrue(empty.events.isEmpty())
        assertEquals(41L, empty.cursor)
        assertTrue(PushKinds.enabled("peer_down", emptyMap()))
        assertFalse(PushKinds.enabled("peer_down", mapOf("peer_down" to false)))
        assertEquals("Disk space is low", PushKinds.label("disk_low"))
        assertEquals(8, PushKinds.KEYS.size)
    }
}

class DashboardFieldsTest {
    @Test fun officialShape() {
        val d = JSONObject("""{"server":{"cpu_percent":12.0,"data_disk_free_gb":212.4,"transcode":{"hw_label":"Intel Arc (VAAPI)","hw_mode":"auto"}},"now_playing":[{"username":"bob","profile":"1080p","item":{"id":7,"title":"Example"}}]}""")
        assertEquals("12%", DashboardFields.cpu(d))
        assertEquals("Intel Arc (VAAPI)", DashboardFields.gpu(d))
        assertEquals("212.4", DashboardFields.freeGb(d))
        val row = DashboardFields.nowPlaying(d).getJSONObject(0)
        assertEquals("Example", DashboardFields.playTitle(row))
        assertEquals("bob", DashboardFields.playWho(row))
        assertEquals("1080p", DashboardFields.playMode(row))
    }
}

class SessionsTest {
    @Test fun upsertSelectRemove() {
        val m = MemorySessions()
        assertNull(m.active())
        val a = ServerSession("https://movies.example.com", "Home", "t1", "alex", true, 1, "2.7.6")
        val b = ServerSession("http://192.0.2.10", "Studio", "t2", "alex", true, 1, "2.7.6")
        m.upsert(a); m.upsert(b)
        assertEquals("http://192.0.2.10", m.active()?.url)
        m.select("https://movies.example.com")
        assertEquals("Home", m.active()?.name)
        val json = m.toJson()
        val m2 = MemorySessions(); m2.load(json)
        assertEquals(2, m2.all().size)
        m2.remove("https://movies.example.com")
        assertEquals("Studio", m2.active()?.name)
    }
}

class ApiExceptionTest {
    @Test fun parsesDetail() {
        assertEquals("Wrong username or password", ApiException.messageFor(401, """{"detail":"Wrong username or password"}"""))
        assertTrue(ApiException.messageFor(500, "").contains("500"))
    }
}

class NavBackStackTest {
    private fun stack(start: String = "home"): NavBackStack {
        var now = 10_000L
        return NavBackStack(start, nowMs = { now += 1_000L; now })
    }

    @Test fun homeIsTheOnlySignedInExit() {
        val n = stack("home")
        assertEquals("home", n.current())
        assertFalse(n.canGoBack())
        assertNull(n.backTarget())
        assertFalse(n.back())
        assertEquals("home", n.current())
    }

    @Test fun backFromAnotherTabGoesToHomeAndDoesNotExit() {
        val n = stack("home")
        n.go("libraries")
        assertEquals(listOf("home", "libraries"), n.snapshot())
        assertTrue(n.canGoBack())
        assertEquals("home", n.backTarget())
        assertTrue(n.back())
        assertEquals("home", n.current())
        assertFalse(n.canGoBack())
        assertFalse(n.back())
    }

    @Test fun detailBackMatchesTheArrowAndKeepsARealStack() {
        val n = stack("home")
        n.go("more")
        n.go("users")
        assertEquals(listOf("home", "more", "users"), n.snapshot())
        assertTrue(n.shouldHandleEdgeSwipe())
        assertTrue(n.back())
        assertEquals("more", n.current())
        assertTrue(n.back())
        assertEquals("home", n.current())
        assertFalse(n.shouldHandleEdgeSwipe())
        assertFalse(n.canGoBack())
    }

    @Test fun quickActionFromHomeReturnsToHomeNotMore() {
        val n = stack("home")
        n.go("users")
        assertEquals(listOf("home", "users"), n.snapshot())
        assertTrue(n.back())
        assertEquals("home", n.current())
    }

    @Test fun addShareFromSharingReturnsToSharing() {
        val n = stack("home")
        n.go("sharing")
        n.go("add-share")
        assertEquals(listOf("home", "sharing", "add-share"), n.snapshot())
        assertTrue(n.shouldHandleEdgeSwipe())
        assertTrue(n.back())
        assertEquals("sharing", n.current())
    }

    @Test fun tabSwitchDropsDetailsAndKeepsHomeUnderneath() {
        val n = stack("home")
        n.go("more")
        n.go("users")
        n.go("libraries")
        assertEquals(listOf("home", "libraries"), n.snapshot())
        assertTrue(n.back())
        assertEquals("home", n.current())
    }

    @Test fun goingHomePopsTheWholeStack() {
        val n = stack("home")
        n.go("more")
        n.go("system")
        n.go("home")
        assertEquals(listOf("home"), n.snapshot())
        assertFalse(n.canGoBack())
    }

    @Test fun setupBackGoesToSignIn() {
        val n = stack("signin")
        n.go("setup")
        assertEquals(listOf("signin", "setup"), n.snapshot())
        assertTrue(n.canGoBack())
        assertFalse(n.shouldHandleEdgeSwipe())
        assertTrue(n.back())
        assertEquals("signin", n.current())
        assertFalse(n.canGoBack())
        assertFalse(n.back())
    }

    @Test fun deepLinkDetailSitsOnHome() {
        val n = NavBackStack("splash", nowMs = { 10_000L })
        n.go("add-share")
        assertEquals(listOf("home", "add-share"), n.snapshot())
        assertTrue(n.back())
        assertEquals("home", n.current())
    }

    @Test fun secondBackInsideCooldownDoesNotPopTwice() {
        var now = 1_000L
        val n = NavBackStack("home") { now }
        n.go("more")
        n.go("users")
        n.go("transcoding")
        assertTrue(n.back())
        assertEquals("users", n.current())
        now += 100
        assertTrue(n.back()) // still can go back, but must not pop again
        assertEquals("users", n.current())
        now += 400
        assertTrue(n.back())
        assertEquals("more", n.current())
    }

    @Test fun edgeSwipeOnlyOnDetails() {
        val n = stack("home")
        assertFalse(n.shouldHandleEdgeSwipe())
        n.go("activity")
        assertFalse(n.shouldHandleEdgeSwipe())
        n.go("account")
        assertTrue(n.shouldHandleEdgeSwipe())
        assertTrue(Routes.isDetail("account"))
        assertTrue(Routes.isDetail("add-share"))
        assertFalse(Routes.isDetail("home"))
        assertFalse(Routes.isDetail("signin"))
    }
}

class ActivityTabsTest {
    @Test fun orderIsNowRecentHistory() {
        assertEquals(listOf("now", "recent", "history"), ActivityTabs.ids)
        assertEquals(listOf("Now", "Recent", "History"), ActivityTabs.labels)
        assertTrue(ActivityTabs.isTab("recent"))
        assertFalse(ActivityTabs.isTab("summary"))
        assertEquals(0, ActivityTabs.indexOf("now"))
        assertEquals(1, ActivityTabs.indexOf("recent"))
        assertEquals(2, ActivityTabs.indexOf("history"))
        assertEquals(0, ActivityTabs.indexOf("nope"))
    }

    @Test fun swipeMovesToTheNeighborAndStopsAtTheEnds() {
        assertEquals("recent", ActivityTabs.next("now"))
        assertEquals("history", ActivityTabs.next("recent"))
        assertNull(ActivityTabs.next("history"))
        assertNull(ActivityTabs.prev("now"))
        assertEquals("now", ActivityTabs.prev("recent"))
        assertEquals("recent", ActivityTabs.prev("history"))
    }
}
