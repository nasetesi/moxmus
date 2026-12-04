package org.movinite.admin.data

import org.json.JSONArray
import org.json.JSONObject

data class ServerSession(
    val url: String,
    val name: String,
    val token: String,
    val username: String,
    val isAdmin: Boolean,
    val userId: Int = 0,
    val serverVersion: String = "",
    val lastError: String? = null,
) {
    fun host(): String = Urls.hostOf(url)
    fun label(): String = name.ifBlank { host() }
    fun toJson(): JSONObject = JSONObject()
        .put("url", url)
        .put("name", name)
        .put("token", token)
        .put("username", username)
        .put("is_admin", isAdmin)
        .put("user_id", userId)
        .put("server_version", serverVersion)

    companion object {
        fun fromJson(o: JSONObject): ServerSession = ServerSession(
            url = Urls.normalize(o.optString("url")),
            name = o.optString("name"),
            token = o.optString("token"),
            username = o.optString("username"),
            isAdmin = o.optBoolean("is_admin"),
            userId = o.optInt("user_id"),
            serverVersion = o.optString("server_version"),
        )
    }
}

class MemorySessions {
    private val list = mutableListOf<ServerSession>()
    var activeUrl: String? = null
        private set

    fun all(): List<ServerSession> = list.toList()
    fun active(): ServerSession? = list.firstOrNull { it.url == activeUrl } ?: list.firstOrNull()

    fun upsert(s: ServerSession) {
        val i = list.indexOfFirst { it.url == s.url }
        if (i >= 0) list[i] = s else list.add(s)
        activeUrl = s.url
    }

    fun remove(url: String) {
        list.removeAll { it.url == url }
        if (activeUrl == url) activeUrl = list.firstOrNull()?.url
    }

    fun select(url: String) {
        if (list.any { it.url == url }) activeUrl = url
    }

    fun toJson(): JSONObject {
        val a = JSONArray()
        list.forEach { a.put(it.toJson()) }
        return JSONObject().put("servers", a).put("active", activeUrl ?: "")
    }

    fun load(json: JSONObject?) {
        list.clear()
        if (json == null) { activeUrl = null; return }
        val a = json.optJSONArray("servers") ?: JSONArray()
        for (i in 0 until a.length()) {
            a.optJSONObject(i)?.let { list.add(ServerSession.fromJson(it)) }
        }
        activeUrl = json.optString("active").ifEmpty { list.firstOrNull()?.url }
    }
}
