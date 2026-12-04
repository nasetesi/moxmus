package org.movinite.admin

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.movinite.admin.data.ActivityFormat
import org.movinite.admin.data.DashboardFields

class ActivityFormatTest {
    private val now = 1_700_000_000L

    private fun ev(json: String) = JSONObject(json)

    @Test fun neverShowsNullOrJsonFromHandoffAndDeviceRows() {
        val handoff = ev("""{"id":1,"ts":${now-300},"actor":"alex","kind":"login","title":null,"device":null,"detail":{"via":"handoff"}}""")
        val device = ev("""{"id":2,"ts":${now-200},"actor":"alex","kind":"device_registered","title":null,"detail":{"device_id":1}}""")
        val rows = ActivityFormat.collapse(listOf(handoff, device), now)
        assertEquals(2, rows.size)
        val login = rows.first { it.action.contains("hand-off") }
        assertEquals("Signed in via hand-off", login.action)
        assertEquals("alex", login.who)
        assertFalse(login.headline().contains("null", true))
        val dev = rows.first { it.action == "Device approved" }
        assertEquals("Device approved", dev.action)
        rows.forEach {
            assertTrue(it.talkBack(), it.looksClean())
            assertFalse(it.headline(), ActivityFormat.rawLeak(it.headline()))
            assertFalse(it.subtitle(), ActivityFormat.rawLeak(it.subtitle()))
        }
    }

    @Test fun neverShowsRawDetailJsonOrNullTitle() {
        val evs = listOf(
            ev("""{"id":10,"ts":${now-60},"actor":"alex","kind":"play_stop","title":"The Mongoose","detail":{"watched_s":42,"position":null,"mode":"progress","quality":null}}"""),
            ev("""{"id":11,"ts":${now-80},"actor":"alex","kind":"play_start","title":"The Mongoose","detail":{"mode":"transcode","quality":"1080p"}}"""),
            ev("""{"id":12,"ts":${now-90},"actor":"alex","kind":"play_start","title":"The Mongoose","detail":null}"""),
            ev("""{"id":13,"ts":${now-40},"actor":"alex","kind":"play_stop","title":"The Lord Of The Rings The Fellowship Of The Ring","detail":{"watched_s":12,"position":null,"mode":"progress","quality":null}}"""),
            ev("""{"id":14,"ts":${now-50},"actor":"alex","kind":"play_start","title":"The Lord Of The Rings The Fellowship Of The Ring","detail":{"mode":"transcode","quality":"1080p"}}"""),
        )
        val rows = ActivityFormat.collapse(evs, now)
        assertEquals(2, rows.size)
        rows.forEach {
            assertTrue(it.talkBack(), it.looksClean())
            assertFalse(ActivityFormat.rawLeak(it.headline()))
            assertFalse(ActivityFormat.rawLeak(it.subtitle()))
            assertFalse("null" in it.headline().lowercase())
            assertFalse(it.subtitle().contains("{"))
            assertFalse(it.action.contains("{"))
        }
        val mongoose = rows.first { it.title.contains("Mongoose") }
        assertEquals("alex", mongoose.who)
        assertEquals("Transcoded 1080p", mongoose.action)
        assertTrue(mongoose.subtitle().contains("Watched 42 s") || mongoose.extra.contains("Watched 42 s"))
        val lotr = rows.first { it.title.contains("Fellowship") }
        assertEquals("Transcoded 1080p", lotr.action)
    }

    @Test fun sharePlayUsesPersonAndTitleNotJson() {
        val ev = ev("""{"id":20,"ts":${now-10},"actor":"alex via Harbor","kind":"share_play","title":"Example Film","detail":{"peer":"Harbor","peer_id":1,"remote_user":"u1","person":"alex","profile":"1080p"}}""")
        val row = ActivityFormat.formatEvent(ev, now)
        assertEquals("alex via Harbor", row.who)
        assertEquals("Watched from Harbor", row.action)
        assertEquals("Example Film", row.title)
        assertTrue(row.looksClean())
        assertFalse(row.subtitle().contains("peer_id"))
    }

    @Test fun historyEventsReadsEventsArray() {
        val data = JSONObject("""{"events":[{"id":1,"kind":"login","actor":"alex","title":null,"ts":$now,"detail":{"via":"handoff"}}],"more":false}""")
        val evs = ActivityFormat.historyEvents(data)
        assertEquals(1, evs.size)
        val rows = ActivityFormat.collapse(evs, now)
        assertEquals("Signed in via hand-off", rows[0].action)
        assertTrue(rows[0].looksClean())
    }

    @Test fun nowStreamsReadsNowArrayNotEvents() {
        val data = JSONObject("""{"now":[{"user_id":2,"username":"bob","item":{"id":7,"title":"Example"},"mode":"transcode","profile":"1080p","started":${now-120},"device":"Phone"}],"at":$now}""")
        val streams = ActivityFormat.nowStreams(data)
        assertEquals(1, streams.size)
        // the old Settings bug: looking at events/items/streams would have missed this
        assertTrue(data.optJSONArray("events") == null)
        val row = ActivityFormat.formatNow(streams[0], now)
        assertEquals("bob", row.who)
        assertEquals("Transcoded 1080p", row.action)
        assertEquals("Example", row.title)
        assertTrue(row.isLive)
        assertTrue(row.looksClean())
        val stop = ActivityFormat.stopBody(streams[0])
        assertEquals(2, stop.getInt("user_id"))
        assertEquals(7, stop.getInt("item_id"))
        assertFalse(stop.has("id"))
    }

    @Test fun optStringNullAndJsonAreScrubbed() {
        val o = ev("""{"title":null,"name":null,"action":null,"detail":{"via":"handoff"},"user":null}""")
        assertEquals("", ActivityFormat.text(o, "title"))
        assertEquals("", ActivityFormat.text(o, "name"))
        assertEquals("", ActivityFormat.titleOf(o))
        assertEquals("", ActivityFormat.whoOf(o).let { if (it == "Someone") "" else it })
        // text() on a JSON object field is empty, not the JSON
        assertEquals("", ActivityFormat.text(o, "detail"))
        assertEquals("handoff", ActivityFormat.text(ActivityFormat.detailOf(o), "via"))
        assertFalse(ActivityFormat.rawLeak(ActivityFormat.titleOf(o)))
    }

    @Test fun recentActivityCardUsesKindLabels() {
        val rec = ev("""{"id":41,"ts":${now-10},"kind":"share_play","who":"alex via Harbor","title":"Example Film","device":"1080p"}""")
        val row = ActivityFormat.formatRecent(rec, now)
        assertEquals("Watched from this server", row.action)
        assertEquals("Example Film", row.title)
        assertEquals("alex via Harbor", row.who)
        assertTrue(row.looksClean())
    }

    @Test fun relativeTimeAndWatched() {
        assertEquals("just now", ActivityFormat.relativeTime(now - 20, now))
        assertEquals("5 min ago", ActivityFormat.relativeTime(now - 300, now))
        assertEquals("2 h ago", ActivityFormat.relativeTime(now - 7200, now))
        assertEquals("42 s", ActivityFormat.fmtWatched(42))
        assertEquals("2 min", ActivityFormat.fmtWatched(90))
    }

    @Test fun dashboardNowPlayingPrefersNowPlayingThenNowArray() {
        val official = ev("""{"now_playing":[{"username":"bob","item":{"title":"Example"},"profile":"1080p"}]}""")
        assertEquals("Example", DashboardFields.playTitle(DashboardFields.nowPlaying(official).getJSONObject(0)))
        val actNow = ev("""{"now":[{"username":"amy","item":{"title":"Other"},"profile":"720p"}]}""")
        assertEquals("Other", DashboardFields.playTitle(DashboardFields.nowPlaying(actNow).getJSONObject(0)))
    }

    @Test fun sharedPlayFromViewerIsReadable() {
        val ev = ev("""{"kind":"play_start","actor":"alex","title":"Shared Movie","detail":{"mode":"shared","quality":"1080p","peer":"Harbor"},"ts":1}""")
        val row = ActivityFormat.formatEvent(ev, 2_000L)
        assertEquals("Shared Movie", row.title)
        assertEquals("Watched from Harbor", row.action)
        assertFalse(ActivityFormat.rawLeak(row.title))
        assertFalse(ActivityFormat.rawLeak(row.action))
        assertFalse(ActivityFormat.rawLeak(row.subtitle()))
        assertTrue(row.looksClean())
        val now = ev("""{"username":"alex","item":{"id":-3,"title":"Shared Movie"},"mode":"shared","profile":"1080p","peer_name":"Harbor","shared":true,"started":1,"jti":"abc"}""")
        val n = ActivityFormat.formatNow(now, 2_000L)
        assertTrue(n.action.startsWith("Watching from"))
        assertEquals("abc", ActivityFormat.stopBody(now).getString("jti"))
        assertEquals(-3, ActivityFormat.stopBody(now).getInt("item_id"))
    }

    @Test fun recentRowsFromDashboardAreCleanAndCollapsed() {
        val dash = ev("""{"recent_activity":[
            {"id":1,"ts":${now-60},"kind":"play_progress","who":"alex","title":"Example Film","device":"1080p"},
            {"id":2,"ts":${now-80},"kind":"play_start","who":"alex","title":"Example Film","device":"1080p"},
            {"id":3,"ts":${now-10},"kind":"login","who":"alex","title":null,"detail":{"via":"handoff"}},
            {"id":4,"ts":${now-120},"kind":"invite_created","who":"alex","title":"Jordan"}
        ]}""")
        val rows = ActivityFormat.recentRows(dash, now, 8)
        assertEquals(3, rows.size)
        rows.forEach { assertTrue(it.talkBack(), it.looksClean()) }
        assertTrue(rows.none { ActivityFormat.rawLeak(it.headline()) || ActivityFormat.rawLeak(it.subtitle()) })
        assertTrue(rows.any { it.title == "Example Film" })
        assertTrue(rows.any { it.action.contains("Signed in") || it.action.contains("hand-off") || it.action.contains("Signed") })
    }

    @Test fun historyOmitsRowsAlreadyInRecent() {
        val evs = listOf(
            ev("""{"id":1,"ts":${now-60},"actor":"alex","kind":"play_start","title":"Example Film","detail":{"mode":"transcode","quality":"1080p"}}"""),
            ev("""{"id":2,"ts":${now-40},"actor":"alex","kind":"play_progress","title":"Example Film","detail":{"watched_s":42,"quality":"1080p"}}"""),
            ev("""{"id":3,"ts":${now-10},"actor":"alex","kind":"login","detail":{"via":"handoff"}}"""),
            ev("""{"id":4,"ts":${now-600},"actor":"riley","kind":"invite_created","title":"Jordan"}"""),
        )
        val history = ActivityFormat.collapse(evs, now)
        val dash = ev("""{"recent_activity":[
            {"id":1,"ts":${now-60},"kind":"play_start","who":"alex","title":"Example Film","device":"1080p"},
            {"id":3,"ts":${now-10},"kind":"login","who":"alex"}
        ]}""")
        val recent = ActivityFormat.recentRows(dash, now)
        val rest = ActivityFormat.withoutDuplicates(history, recent)
        assertTrue(recent.isNotEmpty())
        assertTrue("older invite remains", rest.any { it.title == "Jordan" || it.action.contains("invite") || it.action.contains("Invite") })
        assertTrue("play is not repeated", rest.none { it.title == "Example Film" })
        val keys = recent.map { it.dedupeKey() }.toSet()
        assertTrue("login is not repeated", rest.none { it.dedupeKey() in keys })
        assertEquals(history.filter { it.dedupeKey() !in keys }, rest)
        rest.forEach { assertTrue(it.looksClean()) }
    }

    @Test fun recentEventsReadsRecentActivityArray() {
        val dash = ev("""{"recent_activity":[{"id":1,"kind":"login","who":"alex"}],"events":[{"id":9,"kind":"logout","who":"other"}]}""")
        val evs = ActivityFormat.recentEvents(dash, 8)
        assertEquals(1, evs.size)
        assertEquals("login", evs[0].getString("kind"))
        val bare = ActivityFormat.recentEvents(org.json.JSONArray("""[{"id":2,"kind":"logout","who":"a"}]"""), 8)
        assertEquals(1, bare.size)
        assertEquals(emptyList<org.json.JSONObject>(), ActivityFormat.recentEvents(ev("""{}"""), 8))
    }

}
