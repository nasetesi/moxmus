package org.movinite.admin.data

import org.json.JSONArray
import org.json.JSONObject

/**
 * Turns /api/admin/activity events and Now playing rows into display text.
 * Never shows the word "null" or raw JSON. Unit-tested on the JVM.
 */
object ActivityFormat {

    data class Row(
        val id: String,
        val who: String,
        val action: String,
        val title: String,
        val whenLabel: String,
        val extra: String,
        val ts: Long,
        val icon: String,
        val userId: Int = 0,
        val itemId: Int = 0,
        val jti: String = "",
        val isLive: Boolean = false,
    ) {
        /** First line: person and what they did, or the title if that's all we have. */
        fun headline(): String {
            val left = listOf(who, action).filter { it.isNotBlank() }.joinToString(" · ")
            return left.ifBlank { title }.ifBlank { "Activity" }
        }

        /** Second line: title (if not already the headline), extras, relative time. Never empty junk. */
        fun subtitle(): String {
            val bits = mutableListOf<String>()
            if (title.isNotBlank() && headline() != title) bits.add(title)
            if (extra.isNotBlank()) bits.add(extra)
            if (whenLabel.isNotBlank()) bits.add(whenLabel)
            return bits.joinToString(" · ")
        }

        fun talkBack(): String = listOf(headline(), subtitle()).filter { it.isNotBlank() }.joinToString(". ")

        fun looksClean(): Boolean = listOf(headline(), subtitle(), who, action, title, whenLabel, extra)
            .none { rawLeak(it) }

        /** Stable key so Recent and History do not list the same action twice. */
        fun dedupeKey(): String {
            val playish = action.startsWith("Started") || action.startsWith("Played")
                || action.startsWith("Watched") || action.startsWith("Transcoded")
                || action.startsWith("Remuxed") || action.startsWith("Stopped")
            return if (playish && title.isNotBlank())
                "play|${who.trim().lowercase()}|${title.trim().lowercase()}"
            else
                listOf(who, action, title).joinToString("|") { it.trim().lowercase() }
        }
    }

    /** True if a string would look like a leak of null or JSON to the user. */
    fun rawLeak(s: String?): Boolean {
        if (s.isNullOrBlank()) return false
        val t = s.trim()
        if (t.equals("null", true) || t.equals("undefined", true)) return true
        if (t.startsWith("{") || t.startsWith("[")) return true
        // a bare word null in a label ("Signed in · null")
        if (Regex("""(?i)(^|[·, ]|")null($|[·, "])""").containsMatchIn(t)) return true
        return false
    }

    fun text(o: JSONObject?, key: String): String {
        if (o == null || !o.has(key) || o.isNull(key)) return ""
        val v = o.opt(key) ?: return ""
        if (v is JSONObject || v is JSONArray) return ""
        if (v == JSONObject.NULL) return ""
        val s = v.toString().trim()
        if (s.isEmpty() || s.equals("null", true) || s.equals("undefined", true)) return ""
        return s
    }

    fun detailOf(o: JSONObject?): JSONObject {
        if (o == null) return JSONObject()
        return when (val d = o.opt("detail")) {
            is JSONObject -> d
            is String -> if (d.trim().startsWith("{")) try { JSONObject(d) } catch (_: Exception) { JSONObject() } else JSONObject()
            else -> JSONObject()
        }
    }

    fun kindOf(o: JSONObject?): String = text(o, "kind")

    fun whoOf(o: JSONObject?): String {
        val d = detailOf(o)
        val who = text(o, "actor").ifEmpty { text(o, "username") }
            .ifEmpty { text(o, "user") }
            .ifEmpty { text(o, "who") }
            .ifEmpty { text(d, "username") }
            .ifEmpty { text(d, "person") }
        return who
    }

    fun titleOf(o: JSONObject?): String {
        if (o == null) return ""
        val item = o.optJSONObject("item")
        val fromItem = if (item != null) {
            val show = text(item, "show")
            val ep = buildString {
                val s = if (item.has("season") && !item.isNull("season")) item.optInt("season") else -1
                val e = if (item.has("episode") && !item.isNull("episode")) item.optInt("episode") else -1
                if (s >= 0) append("S").append(s.toString().padStart(2, '0'))
                if (e >= 0) append("E").append(e.toString().padStart(2, '0'))
            }
            val epTitle = text(item, "episode_title")
            when {
                show.isNotBlank() -> listOf(show, ep, epTitle).filter { it.isNotBlank() }.joinToString(" ")
                else -> text(item, "title").ifEmpty { text(item, "name") }
            }
        } else ""
        return fromItem.ifEmpty { text(o, "title") }.ifEmpty { text(o, "name") }
    }

    fun tsOf(o: JSONObject?): Long {
        if (o == null) return 0L
        if (o.has("ts") && !o.isNull("ts")) return o.optLong("ts")
        if (o.has("started") && !o.isNull("started")) return o.optLong("started")
        return 0L
    }

    fun relativeTime(ts: Long, now: Long): String {
        if (ts <= 0L) return ""
        val d = now - ts
        return when {
            d < 90 -> "just now"
            d < 3600 -> "${(d / 60).coerceAtLeast(1)} min ago"
            d < 86400 -> "${(d / 3600).coerceAtLeast(1)} h ago"
            d < 86400 * 7 -> {
                val days = (d / 86400).toInt()
                if (days <= 1) "yesterday" else "$days days ago"
            }
            else -> {
                // YYYY-MM-DD from epoch seconds, UTC is fine for a compact date
                val cal = java.util.Calendar.getInstance()
                cal.timeInMillis = ts * 1000
                val day = cal.get(java.util.Calendar.DAY_OF_MONTH)
                "${cal.getDisplayName(java.util.Calendar.MONTH, java.util.Calendar.SHORT, java.util.Locale.US)} $day"
            }
        }
    }

    fun fmtWatched(seconds: Int): String {
        if (seconds <= 0) return ""
        if (seconds < 60) return "$seconds s"
        val m = (seconds + 30) / 60
        return if (m < 60) "$m min" else "${m / 60} h ${m % 60} min"
    }

    private val LABELS = mapOf(
        "login" to "Signed in",
        "login_failed" to "Sign-in failed",
        "logout" to "Signed out",
        "password_changed" to "Changed password",
        "session_revoked" to "Signed out a device",
        "signed_out_everywhere" to "Signed out everywhere",
        "play_start" to "Started",
        "play_stop" to "Stopped",
        "play_progress" to "Played",
        "invite_created" to "Created an invite",
        "invite_sent" to "Emailed an invite",
        "invite_send_failed" to "Invite email failed",
        "invite_accepted" to "Joined from an invite",
        "invite_revoked" to "Revoked an invite",
        "user_created" to "Added a user",
        "user_deleted" to "Deleted a user",
        "role_changed" to "Changed a role",
        "libraries_changed" to "Changed library access",
        "user_disabled" to "Turned an account off",
        "user_enabled" to "Turned an account on",
        "password_reset" to "Set a password",
        "gmail_connected" to "Connected Gmail",
        "gmail_disconnected" to "Disconnected Gmail",
        "gmail_error" to "Gmail problem",
        "email_error" to "Email sending problem",
        "email_test" to "Sent a test email",
        "library_added" to "Added a library",
        "library_removed" to "Removed a library",
        "scan_started" to "Started a scan",
        "settings_changed" to "Changed settings",
        "server_started" to "Server started",
        "device_registered" to "Device approved",
        "device_revoked" to "Removed a download device",
        "download_requested" to "Asked to download",
        "download_ready" to "Download prepared",
        "download_started" to "Started downloading",
        "download_complete" to "Downloaded",
        "download_deleted" to "Deleted a download",
        "download_revoked" to "Download taken back",
        "download_failed" to "Download failed",
        "password_reset_requested" to "Asked to reset a password",
        "password_reset_completed" to "Reset their password",
        "email_changed" to "Changed their email",
        "share_code" to "Made a share code",
        "share_invite" to "Invited a server",
        "share_pair" to "Server connected with a code",
        "share_accept" to "Added a shared server",
        "share_play" to "Watched from this server",
        "share_stop" to "Stopped sharing",
        "share_remove" to "Removed a shared library",
        "share_revoked" to "A server stopped sharing with us",
        "share_left" to "A server left",
        "share_edit" to "Changed what is shared",
        "share_blocked" to "Refused a shared server",
    )

    private val ICONS = mapOf(
        "login" to "in", "login_failed" to "warn", "logout" to "out",
        "password_changed" to "key", "session_revoked" to "out", "signed_out_everywhere" to "out",
        "play_start" to "play", "play_stop" to "stop", "play_progress" to "play",
        "invite_created" to "mail", "invite_sent" to "mail", "invite_send_failed" to "warn",
        "invite_accepted" to "user", "invite_revoked" to "mail",
        "user_created" to "user", "user_deleted" to "user", "role_changed" to "user",
        "libraries_changed" to "user", "user_disabled" to "user", "user_enabled" to "user",
        "password_reset" to "key", "gmail_connected" to "mail", "gmail_disconnected" to "mail",
        "gmail_error" to "warn", "email_error" to "warn", "email_test" to "mail",
        "library_added" to "lib", "library_removed" to "lib", "scan_started" to "lib",
        "settings_changed" to "gear", "server_started" to "gear",
        "device_registered" to "dl", "device_revoked" to "dl",
        "download_requested" to "dl", "download_ready" to "dl", "download_started" to "dl",
        "download_complete" to "dl", "download_deleted" to "dl", "download_revoked" to "warn",
        "download_failed" to "warn", "password_reset_requested" to "key",
        "password_reset_completed" to "key", "email_changed" to "mail",
        "share_code" to "mail", "share_invite" to "mail", "share_pair" to "lib",
        "share_accept" to "lib", "share_play" to "play", "share_stop" to "warn",
        "share_remove" to "lib", "share_revoked" to "warn", "share_left" to "warn",
        "share_edit" to "lib", "share_blocked" to "warn",
    )

    fun iconOf(kind: String): String = ICONS[kind] ?: "gear"

    fun actionLabel(kind: String, detail: JSONObject = JSONObject(), watchedS: Int = 0, quality: String = "", mode: String = ""): String {
        val via = text(detail, "via")
        if (kind == "login" && via.equals("handoff", true)) return "Signed in via hand-off"
        if (kind == "device_registered") return "Device approved"
        val q = quality.ifEmpty { text(detail, "quality") }
        val m = mode.ifEmpty { text(detail, "mode") }
        val watched = if (watchedS > 0) watchedS else detail.optInt("watched_s", 0)
        val playish = kind in setOf("play_start", "play_stop", "play_progress")
        if (playish) {
            val transcoded = m == "transcode" && q.isNotBlank() && q !in setOf("remux", "audio")
            return when {
                transcoded -> "Transcoded $q"
                m == "remux" -> "Remuxed"
                m == "direct" || m == "music" -> "Played"
                m == "shared" -> {
                    val peer = text(detail, "peer")
                    if (peer.isNotBlank()) "Watched from $peer" else "Watched from a shared server"
                }
                watched > 0 -> "Watched ${fmtWatched(watched)}"
                kind == "play_start" -> "Started"
                kind == "play_stop" -> "Stopped"
                else -> "Played"
            }
        }
        if (kind == "share_play") {
            val peer = text(detail, "peer")
            return if (peer.isNotBlank()) "Watched from $peer" else "Watched from this server"
        }
        return LABELS[kind] ?: kind.replace('_', ' ').replaceFirstChar { if (it.isLowerCase()) it.titlecase() else it.toString() }.ifBlank { "Activity" }
    }

    fun extraBits(kind: String, o: JSONObject, detail: JSONObject, watchedS: Int = 0, alreadyInAction: String): String {
        val bits = mutableListOf<String>()
        val device = text(o, "device")
        if (device.isNotBlank() && kind != "device_registered") bits.add(device)
        val q = text(detail, "quality")
        val m = text(detail, "mode")
        val watched = if (watchedS > 0) watchedS else detail.optInt("watched_s", 0)
        if (kind in setOf("play_start", "play_stop", "play_progress")) {
            if (watched > 0 && "Watched" !in alreadyInAction) bits.add("Watched ${fmtWatched(watched)}")
            if (m == "direct") bits.add("Direct play")
            if (m == "music") bits.add("Music")
        }
        if (kind.startsWith("download_")) {
            if (q.isNotBlank()) bits.add(q)
        }
        text(detail, "email").takeIf { it.isNotBlank() }?.let { bits.add(it) }
        text(detail, "role").takeIf { it.isNotBlank() }?.let { bits.add(it) }
        text(detail, "reason").takeIf { it.isNotBlank() }?.let { bits.add(it) }
        if (detail.has("keys")) {
            val keys = detail.optJSONArray("keys")
            if (keys != null) {
                val joined = (0 until keys.length()).map { keys.optString(it) }.filter { it.isNotBlank() && it != "null" }
                if (joined.isNotEmpty()) bits.add(joined.joinToString(", "))
            }
        }
        val peer = text(detail, "peer")
        if (kind == "share_play" && peer.isNotBlank() && peer !in alreadyInAction) {
            // already in the action
        }
        return bits.filter { it.isNotBlank() && !rawLeak(it) }.distinct().joinToString(" · ")
    }

    fun historyEvents(data: Any): List<JSONObject> {
        val arr = when (data) {
            is JSONArray -> data
            is JSONObject -> data.optJSONArray("events") ?: data.optJSONArray("items") ?: JSONArray()
            else -> JSONArray()
        }
        return (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
    }

    fun nowStreams(data: Any): List<JSONObject> {
        val arr = when (data) {
            is JSONArray -> data
            is JSONObject -> data.optJSONArray("now")
                ?: data.optJSONArray("now_playing")
                ?: data.optJSONArray("streams")
                ?: JSONArray()
            else -> JSONArray()
        }
        return (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
    }

    fun formatEvent(o: JSONObject, now: Long, watchedS: Int = 0, quality: String = "", mode: String = "", kindOverride: String? = null): Row {
        val kind = kindOverride ?: kindOf(o)
        val d = detailOf(o)
        val action = actionLabel(kind, d, watchedS, quality, mode)
        val who = whoOf(o).ifBlank { if (kind.startsWith("server") || kind == "settings_changed") "Server" else "" }
            .ifBlank { "Someone" }
        val title = titleOf(o)
        val ts = tsOf(o)
        return Row(
            id = text(o, "id").ifEmpty { "${ts}:${kind}:${title}" },
            who = who,
            action = action,
            title = title,
            whenLabel = relativeTime(ts, now),
            extra = extraBits(kind, o, d, watchedS, action),
            ts = ts,
            icon = if (kind in setOf("play_start", "play_stop", "play_progress") && action.startsWith("Transcoded") || action.startsWith("Played") || action.startsWith("Watched") || action.startsWith("Remuxed")) "play" else iconOf(kind),
            userId = o.optInt("user_id", 0),
            itemId = o.optInt("item_id", 0).let { if (it != 0) it else o.optJSONObject("item")?.optInt("id") ?: 0 },
        )
    }

    private fun playKey(o: JSONObject): String {
        val who = whoOf(o).lowercase()
        val item = o.optInt("item_id", 0).let { if (it != 0) it.toString() else o.optJSONObject("item")?.opt("id")?.toString() ?: "" }
        val title = titleOf(o).lowercase()
        return "$who|${item.ifBlank { title }}"
    }

    private fun isPlay(kind: String) = kind in setOf("play_start", "play_stop", "play_progress")

    /**
     * Collapse repeated start / progress / stop rows for the same play into one row,
     * keeping the best quality and watched time.
     */
    fun collapse(events: List<JSONObject>, now: Long): List<Row> {
        data class Sess(
            val key: String,
            val events: MutableList<JSONObject>,
            var start: Long,
            var end: Long,
        )
        val sessions = mutableListOf<Sess>()
        val passthrough = mutableListOf<Pair<Int, JSONObject>>()

        // Process newest-first list by scanning oldest-first within each play key,
        // but keep non-play events in place.
        val open = mutableMapOf<String, Sess>()
        // Walk oldest first so start then stop folds naturally
        events.forEachIndexed { idx, ev ->
            val kind = kindOf(ev)
            if (!isPlay(kind)) {
                passthrough.add(idx to ev)
                return@forEachIndexed
            }
            val key = playKey(ev)
            val ts = tsOf(ev)
            val existing = open[key]
            // New session if: no open session, or this event is more than 15 min from the session, or
            // we already closed on a stop and this is a later (in time) start after a gap.
            val belongs = existing != null && ts in (existing.start - 30) until (existing.end + 15 * 60 + 30)
            if (belongs && existing != null) {
                existing.events.add(ev)
                if (ts < existing.start) existing.start = ts
                if (ts > existing.end) existing.end = ts
            } else {
                val s = Sess(key, mutableListOf(ev), if (ts > 0) ts else 0, if (ts > 0) ts else 0)
                sessions.add(s)
                open[key] = s
            }
        }
        // Map session -> newest original index (for sort)
        val sessionRows = sessions.map { s ->
            val newestIdx = events.indices.filter { events[it] in s.events }.maxOrNull() ?: 0
            // "in" on JSONObject is referential - they are the same objects. Good.
            newestIdx to foldPlay(s.events, now)
        }
        val otherRows = passthrough.map { (idx, ev) -> idx to formatEvent(ev, now) }
        return (sessionRows + otherRows).sortedBy { it.first }.map { it.second }
    }

    private fun foldPlay(evs: List<JSONObject>, now: Long): Row {
        var mode = ""
        var quality = ""
        var watched = 0
        var newest: JSONObject = evs.first()
        var newestTs = Long.MIN_VALUE
        var kind = "play_start"
        for (e in evs) {
            val d = detailOf(e)
            val m = text(d, "mode")
            if (m.isNotBlank() && m != "progress") mode = m
            val q = text(d, "quality")
            if (q.isNotBlank()) quality = q
            val w = d.optInt("watched_s", 0)
            if (w > watched) watched = w
            val ts = tsOf(e)
            if (ts >= newestTs) {
                newestTs = ts
                newest = e
                kind = kindOf(e)
            }
        }
        // Prefer a single "played" style label for a collapsed session
        val useKind = when {
            watched > 0 || quality.isNotBlank() || (mode.isNotBlank() && mode != "progress") -> "play_stop"
            else -> kind
        }
        return formatEvent(newest, now, watchedS = watched, quality = quality, mode = mode, kindOverride = useKind)
    }

    fun formatNow(o: JSONObject, now: Long): Row {
        val title = titleOf(o)
        val who = whoOf(o).ifBlank { "Someone" }
        val d = detailOf(o)
        val mode = text(o, "mode").ifEmpty { text(d, "mode") }
        val profile = text(o, "profile").ifEmpty { text(d, "quality") }.ifEmpty { text(d, "profile") }
        val trans = o.optJSONObject("transcode")
        val encoder = trans?.let { text(it, "encoder") } ?: ""
        val action = when {
            mode == "transcode" || (trans != null && text(trans, "profile") !in setOf("", "remux") && mode != "direct") -> {
                val q = profile.ifEmpty { text(trans, "profile") }
                if (q.isNotBlank() && q !in setOf("remux", "audio")) "Transcoded $q" else "Transcoding"
            }
            mode == "remux" -> "Remuxing"
            mode == "music" -> "Playing music"
            mode == "direct" -> "Playing"
            o.optBoolean("shared") || text(o, "peer_name").isNotBlank() -> {
                val peer = text(o, "peer_name").ifEmpty { text(o, "peer") }
                if (peer.isNotBlank()) "Watching from $peer" else "Watching from a shared server"
            }
            else -> "Playing"
        }
        val started = if (o.has("started") && !o.isNull("started")) o.optLong("started") else tsOf(o)
        val bits = mutableListOf<String>()
        if (encoder.isNotBlank() && encoder != "cpu" && "Transcoded" in action) bits.add("GPU")
        val device = text(o, "device")
        if (device.isNotBlank()) bits.add(device)
        val peer = text(o, "peer_name")
        if (peer.isNotBlank() && peer !in action) bits.add("via $peer")
        if (started > 0) {
            val dur = (now - started).toInt().coerceAtLeast(1)
            bits.add("for ${fmtWatched(dur)}")
        }
        val itemId = o.optJSONObject("item")?.optInt("id") ?: o.optInt("item_id", 0)
        return Row(
            id = "now:${o.opt("user_id")}:${itemId}:${text(o, "jti")}",
            who = who,
            action = action,
            title = title,
            whenLabel = "",
            extra = bits.filter { it.isNotBlank() && !rawLeak(it) }.joinToString(" · "),
            ts = started,
            icon = "play",
            userId = o.optInt("user_id", 0),
            itemId = itemId,
            jti = text(o, "jti"),
            isLive = true,
        )
    }

    fun stopBody(o: JSONObject): JSONObject {
        val item = o.optJSONObject("item")
        val body = JSONObject()
        val uid = o.optInt("user_id", 0)
        val iid = when {
            item != null && item.has("id") && !item.isNull("id") -> item.optInt("id")
            o.has("item_id") && !o.isNull("item_id") -> o.optInt("item_id")
            else -> 0
        }
        if (uid != 0) body.put("user_id", uid)
        if (iid != 0) body.put("item_id", iid)
        val jti = text(o, "jti")
        if (jti.isNotBlank()) body.put("jti", jti)
        return body
    }

    fun stopBody(row: Row): JSONObject {
        val body = JSONObject()
        if (row.userId != 0) body.put("user_id", row.userId)
        if (row.itemId != 0) body.put("item_id", row.itemId)
        if (row.jti.isNotBlank()) body.put("jti", row.jti)
        return body
    }

    fun formatRecent(o: JSONObject, now: Long): Row {
        // dashboard recent_activity: id, ts, kind, who, title, device — no detail
        val kind = kindOf(o)
        val fake = JSONObject()
            .put("kind", kind)
            .put("actor", text(o, "who").ifEmpty { text(o, "actor") })
            .put("title", text(o, "title"))
            .put("device", text(o, "device"))
            .put("ts", tsOf(o))
            .put("id", o.opt("id"))
        return formatEvent(fake, now)
    }

    /** Dashboard recent_activity, or a bare events array, newest first, capped. */
    fun recentEvents(data: Any?, limit: Int = 8): List<JSONObject> {
        val arr = when (data) {
            is JSONArray -> data
            is JSONObject -> data.optJSONArray("recent_activity")
                ?: data.optJSONArray("events")
                ?: JSONArray()
            else -> JSONArray()
        }
        val n = minOf(limit.coerceAtLeast(0), arr.length())
        return (0 until n).mapNotNull { arr.optJSONObject(it) }
    }

    fun normalizeRecent(o: JSONObject): JSONObject = JSONObject()
        .put("kind", kindOf(o))
        .put("actor", text(o, "who").ifEmpty { text(o, "actor") })
        .put("title", text(o, "title"))
        .put("device", text(o, "device"))
        .put("ts", tsOf(o))
        .put("id", o.opt("id"))

    /** Formatted, collapsed rows for the Activity tab's Recent summary. */
    fun recentRows(data: Any?, now: Long, limit: Int = 8): List<Row> =
        collapse(recentEvents(data, limit).map { normalizeRecent(it) }, now)

    /** Drop History rows already shown in Recent (same person, action and title). */
    fun withoutDuplicates(history: List<Row>, alreadyShown: List<Row>): List<Row> {
        val keys = alreadyShown.map { it.dedupeKey() }.filter { it.isNotBlank() && it != "||" }.toSet()
        if (keys.isEmpty()) return history
        return history.filter { it.dedupeKey() !in keys }
    }
}
