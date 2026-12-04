package org.movinite.admin.data

import org.json.JSONArray
import org.json.JSONObject

/** Pure helpers, unit-tested on the JVM. */
object DeviceIds {
    /** 2.7.6: 8-64 letters, digits, hyphen or underscore. */
    fun isValid(id: String?): Boolean = id != null && id.matches(Regex("[A-Za-z0-9_-]{8,64}"))

    fun toHex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }

    fun newId(random: (ByteArray) -> Unit = { java.security.SecureRandom().nextBytes(it) }): String {
        val b = ByteArray(16)
        random(b)
        return toHex(b)
    }
}

object Urls {
    fun normalize(raw: String?): String {
        var s = (raw ?: "").trim()
        if (s.isEmpty()) return ""
        if (!s.contains("://")) s = "http://$s"
        while (s.endsWith("/")) s = s.dropLast(1)
        return s
    }

    fun join(base: String, path: String): String {
        val b = normalize(base)
        if (path.startsWith("http://") || path.startsWith("https://")) return path
        return if (path.startsWith("/")) b + path else "$b/$path"
    }

    fun hostOf(url: String): String = try {
        val u = java.net.URI(normalize(url))
        val host = u.host ?: url
        if (u.port > 0 && u.port != 80 && u.port != 443) "$host:${u.port}" else host
    } catch (_: Exception) { url }
}

object Destinations {
    const val HOME = "home"
    const val SETUP = "setup"
    const val SHARE = "share"
    const val ACCOUNT = "account"
    const val ACTION = "org.movinite.admin.OPEN"
    const val EXTRA_DESTINATION = "destination"
    const val EXTRA_SERVER = "server"
    const val EXTRA_CODE = "code"

    fun normalize(dest: String?): String = when (dest?.trim()?.lowercase()) {
        SETUP, SHARE, ACCOUNT, HOME -> dest.trim().lowercase()
        else -> HOME
    }
}

object Handoff {
    fun startBody(deviceId: String): JSONObject =
        JSONObject().put("device_id", deviceId)

    fun parseStart(json: JSONObject?): Start? {
        if (json == null) return null
        val code = json.optString("code").trim()
        if (code.isEmpty()) return null
        return Start(code, json.optInt("expires_in", 0))
    }

    fun redeemBody(code: String, deviceId: String, deviceName: String): JSONObject =
        JSONObject()
            .put("code", code)
            .put("device_id", deviceId)
            .put("device_name", deviceName)

    fun parseRedeem(json: JSONObject?): Redeem? {
        if (json == null) return null
        val token = json.optString("token").trim()
        if (token.isEmpty()) return null
        val user = json.optJSONObject("user")
        val username = user?.optString("username")?.ifEmpty { json.optString("username") } ?: json.optString("username")
        val role = user?.optString("role") ?: json.optString("role")
        val isAdmin = (user?.optBoolean("is_admin") == true) || json.optBoolean("is_admin") || role == "admin"
        return Redeem(
            token = token,
            username = username,
            isAdmin = isAdmin,
            userId = user?.optInt("id", 0) ?: json.optInt("user_id", 0),
            role = role,
            serverName = json.optString("server_name"),
            serverVersion = json.optString("server_version"),
            tokenDays = json.optInt("token_days", 180),
        )
    }

    fun isAdminFrom(me: JSONObject?): Boolean {
        if (me == null) return false
        return me.optBoolean("is_admin") || me.optString("role") == "admin"
    }

    data class Start(val code: String, val expiresIn: Int)
    data class Redeem(
        val token: String,
        val username: String,
        val isAdmin: Boolean,
        val userId: Int,
        val role: String = "",
        val serverName: String,
        val serverVersion: String,
        val tokenDays: Int = 180,
    )
}

object AdminGate {
    /** Non-admins see only the polite "for server admins" screen. */
    fun allow(isAdmin: Boolean): Boolean = isAdmin

    const val TITLE = "MOXMUS Settings is for server admins"
    const val BODY = "Ask an administrator if you need to change something on this server."
}

object PushKinds {
    val ALL = listOf(
        "peer_down" to "A shared server can't be reached",
        "transcode_failed" to "A video could not be converted",
        "playback_problem" to "Playback problem",
        "share_request" to "A server connected a share",
        "user_signup" to "An invite was accepted",
        "disk_low" to "Disk space is low",
        "update_available" to "An update is available",
        "server_started" to "The server started",
    )
    val KEYS = ALL.map { it.first }

    fun label(kind: String): String = ALL.firstOrNull { it.first == kind }?.second ?: kind

    fun parseEvent(json: JSONObject?): PushEvent? {
        if (json == null) return null
        val kind = json.optString("kind").ifEmpty { json.optString("type") }
        if (kind.isEmpty()) return null
        val title = json.optString("title").ifEmpty { label(kind) }
        val body = json.optString("body").ifEmpty { json.optString("message") }
        val idNum = json.optLong("id", -1L)
        val id = if (idNum >= 0) idNum.toString() else json.optString("id").ifEmpty { json.optString("ts") }
        val ts = when {
            json.has("ts") -> json.optLong("ts")
            json.has("time") -> json.optLong("time")
            else -> 0L
        }
        val severity = json.optString("severity").ifEmpty { "info" }
        return PushEvent(id, kind, title, body, ts, severity, idNum)
    }

    fun parseEvents(raw: String): List<PushEvent> = parsePage(raw).events

    fun parsePage(raw: String): PushPage {
        val t = raw.trim()
        if (t.isEmpty()) return PushPage(emptyList(), 0L, false)
        return try {
            when {
                t.startsWith("[") -> {
                    val a = JSONArray(t)
                    val events = (0 until a.length()).mapNotNull { parseEvent(a.optJSONObject(it)) }
                    val cursor = events.map { it.idNum }.filter { it >= 0 }.maxOrNull() ?: 0L
                    PushPage(events, cursor, false)
                }
                t.startsWith("{") -> {
                    val o = JSONObject(t)
                    val arr = o.optJSONArray("events") ?: o.optJSONArray("items")
                    val events = if (arr != null) (0 until arr.length()).mapNotNull { parseEvent(arr.optJSONObject(it)) }
                    else listOfNotNull(parseEvent(o))
                    val fromEvents = events.map { it.idNum }.filter { it >= 0 }.maxOrNull() ?: 0L
                    val cursor = if (o.has("cursor")) o.optLong("cursor") else fromEvents
                    PushPage(events, cursor, o.optBoolean("more"))
                }
                else -> PushPage(emptyList(), 0L, false)
            }
        } catch (_: Exception) { PushPage(emptyList(), 0L, false) }
    }

    fun enabled(kind: String, prefs: Map<String, Boolean>): Boolean =
        prefs[kind] != false  // default on
}

data class PushEvent(
    val id: String,
    val kind: String,
    val title: String,
    val body: String,
    val ts: Long,
    val severity: String = "info",
    val idNum: Long = -1L,
)

data class PushPage(
    val events: List<PushEvent>,
    val cursor: Long,
    val more: Boolean,
)

/** Reads GET /api/settings/dashboard, with the 2.7.5 fallback shape. */
object DashboardFields {
    fun server(d: JSONObject): JSONObject = d.optJSONObject("server") ?: JSONObject()

    fun cpu(d: JSONObject): String {
        val s = server(d)
        if (s.has("cpu_percent")) {
            val v = s.optDouble("cpu_percent")
            return if (v == v.toLong().toDouble()) "${v.toLong()}%" else "$v%"
        }
        val st = d.optJSONObject("status") ?: JSONObject()
        val sys = d.optJSONObject("system") ?: d
        val raw = st.opt("cpu") ?: st.optJSONObject("cpu")?.opt("used") ?: sys.opt("cpu")
        return raw?.toString()?.ifBlank { "—" } ?: "—"
    }

    fun gpu(d: JSONObject): String {
        val tr = server(d).optJSONObject("transcode")
        if (tr != null) {
            val label = tr.optString("hw_label").ifEmpty { tr.optString("hw_method") }
            if (label.isNotBlank() && label != "off") return label
            if (tr.optString("hw_mode") == "off") return "Off"
            if (label.isNotBlank()) return label
        }
        val st = d.optJSONObject("status") ?: JSONObject()
        return st.optString("gpu").ifEmpty { st.optJSONObject("hw")?.optString("label") ?: "—" }
    }

    fun freeGb(d: JSONObject): String {
        val s = server(d)
        if (s.has("data_disk_free_gb")) {
            val v = s.optDouble("data_disk_free_gb")
            return if (v == v.toLong().toDouble()) v.toLong().toString() else String.format("%.1f", v)
        }
        val sys = d.optJSONObject("system") ?: d
        val st = d.optJSONObject("status") ?: JSONObject()
        val raw = sys.opt("data_disk_free_gb") ?: st.opt("free_gb")
        return raw?.toString() ?: "—"
    }

    fun nowPlaying(d: JSONObject): JSONArray {
        d.optJSONArray("now_playing")?.let { return it }
        d.optJSONArray("now")?.let { return it }
        val now = d.optJSONObject("now") ?: JSONObject()
        return now.optJSONArray("now") ?: now.optJSONArray("streams") ?: now.optJSONArray("playing") ?: now.optJSONArray("items") ?: JSONArray()
    }

    fun playTitle(it: JSONObject): String {
        val item = it.optJSONObject("item")
        return item?.optString("title")?.ifEmpty { item.optString("name") }
            ?: it.optString("title").ifEmpty { it.optString("name") }
    }

    fun playWho(it: JSONObject): String =
        it.optString("username").ifEmpty { it.optString("user") }

    fun playMode(it: JSONObject): String =
        it.optString("profile").ifEmpty { it.optString("quality").ifEmpty { it.optString("mode") } }
}

object Routes {
    val tabs = listOf("home", "libraries", "activity", "sharing", "more")
    val auth = setOf("splash", "signin", "setup", "admin-only")

    fun isTab(route: String): Boolean = route in tabs
    fun isAuth(route: String): Boolean = route in auth
    fun isDetail(route: String): Boolean = !isTab(route) && !isAuth(route)

    fun fromDestination(dest: String): String = when (Destinations.normalize(dest)) {
        Destinations.SETUP -> "setup"
        Destinations.SHARE -> "add-share"
        Destinations.ACCOUNT -> "account"
        else -> "home"
    }
}

/** Tabs on the Activity screen, left to right. Swipe left goes next, swipe right goes previous. */
object ActivityTabs {
    val ids = listOf("now", "recent", "history")
    val labels = listOf("Now", "Recent", "History")

    fun isTab(id: String): Boolean = id in ids
    fun indexOf(id: String): Int = ids.indexOf(id).let { if (it < 0) 0 else it }
    fun next(id: String): String? = ids.getOrNull(indexOf(id) + 1)
    fun prev(id: String): String? = ids.getOrNull(indexOf(id) - 1)
}


/**
 * In-app back stack so the system back gesture, a left-edge swipe, and the
 * top-bar back arrow all do the same thing. The app only exits from Home
 * (or from a sign-in / admin-only screen, where there is nowhere to go).
 */
class NavBackStack(initial: String = "splash", private val nowMs: () -> Long = { System.currentTimeMillis() }) {
    private val stack = mutableListOf(initial)
    private var lastBackAt = 0L

    fun current(): String = stack.last()
    fun snapshot(): List<String> = stack.toList()

    fun canGoBack(): Boolean = backTarget() != null

    /** Where back would land, or null if the activity should finish. */
    fun backTarget(): String? {
        if (stack.size > 1) return stack[stack.size - 2]
        if (current() == "setup") return "signin"
        return null
    }

    fun go(route: String) {
        if (route == current()) return
        when {
            route == "splash" || route == "signin" || route == "admin-only" -> {
                stack.clear()
                stack.add(route)
            }
            route == "setup" -> {
                if (current() == "signin") stack.add("setup")
                else { stack.clear(); stack.add("setup") }
            }
            route == "home" -> {
                if ("home" in stack) {
                    while (current() != "home") stack.removeAt(stack.lastIndex)
                } else {
                    stack.clear()
                    stack.add("home")
                }
            }
            Routes.isTab(route) -> {
                if ("home" in stack) {
                    while (current() != "home") stack.removeAt(stack.lastIndex)
                } else {
                    stack.clear()
                    stack.add("home")
                }
                stack.add(route)
            }
            else -> {
                if (Routes.isAuth(current()) || current() == "splash") {
                    stack.clear()
                    stack.add("home")
                }
                stack.add(route)
            }
        }
    }

    /**
     * Pop to the previous screen. Returns false when the caller should
     * finish the activity (Home tab, or a root sign-in screen).
     * A short cooldown avoids a system edge swipe and an in-app swipe
     * popping twice.
     */
    fun back(): Boolean {
        val now = nowMs()
        if (lastBackAt != 0L && now - lastBackAt < 400L) return canGoBack()
        val target = backTarget() ?: return false
        lastBackAt = now
        if (stack.size > 1) {
            stack.removeAt(stack.lastIndex)
        } else {
            stack.clear()
            stack.add(target)
        }
        return true
    }

    fun shouldHandleEdgeSwipe(): Boolean = canGoBack() && Routes.isDetail(current())
}
