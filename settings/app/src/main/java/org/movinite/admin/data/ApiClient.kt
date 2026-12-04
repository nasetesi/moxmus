package org.movinite.admin.data

import org.json.JSONArray
import org.json.JSONObject
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets

class ApiException(val code: Int, val body: String) : Exception(messageFor(code, body)) {
    companion object {
        fun messageFor(code: Int, body: String): String {
            val t = body.trim()
            if (t.startsWith("{")) {
                try {
                    val o = JSONObject(t)
                    val d = o.opt("detail")
                    val msg = when (d) {
                        is String -> d
                        is JSONArray -> if (d.length() > 0) d.opt(0).toString() else null
                        else -> null
                    } ?: o.optString("message").ifEmpty { o.optString("error") }
                    if (msg.isNotBlank()) return msg
                } catch (_: Exception) {}
            }
            return if (t.isNotBlank() && t.length < 200) t else "The server answered HTTP $code"
        }
    }
}

class ApiClient(
    var base: String,
    var token: String? = null,
    var userAgent: String = "MoviniteSettings/1.0.6",
    var connectTimeoutMs: Int = 15000,
    var readTimeoutMs: Int = 30000,
) {
    fun open(path: String, method: String = "GET"): HttpURLConnection {
        val url = Urls.join(base, path)
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = connectTimeoutMs
        conn.readTimeout = readTimeoutMs
        conn.requestMethod = method
        conn.setRequestProperty("Accept", "application/json")
        conn.setRequestProperty("User-Agent", userAgent)
        val tok = token
        if (!tok.isNullOrBlank()) {
            conn.setRequestProperty("Authorization", "Bearer $tok")
            conn.setRequestProperty("X-Movinite-Session", tok)
            conn.setRequestProperty("Cookie", "ms_session=$tok")
        }
        return conn
    }

    fun getText(path: String): String {
        val conn = open(path, "GET")
        return try { readResponse(conn) } finally { conn.disconnect() }
    }

    fun getJson(path: String): JSONObject = JSONObject(getText(path).ifEmpty { "{}" })

    fun getArray(path: String): JSONArray {
        val t = getText(path).ifEmpty { "[]" }
        val trimmed = t.trim()
        if (trimmed.startsWith("{")) {
            val o = JSONObject(trimmed)
            return o.optJSONArray("items") ?: o.optJSONArray("results") ?: JSONArray()
        }
        return JSONArray(trimmed)
    }

    fun sendJson(path: String, method: String, body: JSONObject?): JSONObject {
        val conn = open(path, method)
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        val raw = (body ?: JSONObject()).toString().toByteArray(StandardCharsets.UTF_8)
        conn.outputStream.use { it.write(raw) }
        return try {
            val resp = readResponse(conn)
            JSONObject(resp.ifEmpty { "{\"ok\":true}" })
        } finally { conn.disconnect() }
    }

    fun post(path: String, body: JSONObject? = null): JSONObject = sendJson(path, "POST", body)
    fun put(path: String, body: JSONObject? = null): JSONObject = sendJson(path, "PUT", body)

    fun delete(path: String): JSONObject {
        val conn = open(path, "DELETE")
        return try {
            val resp = readResponse(conn)
            JSONObject(resp.ifEmpty { "{\"ok\":true}" })
        } finally { conn.disconnect() }
    }

    /** Read an SSE stream until [stop] returns true. Calls [onEvent] with each data payload. */
    fun readSse(path: String, stop: () -> Boolean, onEvent: (String) -> Unit) {
        readSse(path, null, stop, onEvent)
    }

    fun readSse(path: String, lastEventId: String?, stop: () -> Boolean, onEvent: (String) -> Unit) {
        val conn = open(path, "GET")
        conn.setRequestProperty("Accept", "text/event-stream")
        if (!lastEventId.isNullOrBlank()) conn.setRequestProperty("Last-Event-ID", lastEventId)
        conn.readTimeout = 0
        try {
            val code = conn.responseCode
            val stream = if (code >= 400) conn.errorStream else conn.inputStream
            if (code >= 400) throw ApiException(code, stream?.let { readAll(it) } ?: "")
            val dataBuf = StringBuilder()
            var eventId: String? = null
            stream.bufferedReader(StandardCharsets.UTF_8).use { reader ->
                while (!stop()) {
                    val line = reader.readLine() ?: break
                    when {
                        line.startsWith(":") -> { /* comment / ping */ }
                        line.startsWith("id:") -> eventId = line.removePrefix("id:").trim()
                        line.startsWith("data:") -> dataBuf.append(line.removePrefix("data:").trim()).append('\n')
                        line.isEmpty() -> {
                            val data = dataBuf.toString().trim()
                            dataBuf.setLength(0)
                            if (data.isNotEmpty()) onEvent(data)
                            eventId = null
                        }
                    }
                }
            }
        } finally { conn.disconnect() }
    }

    private fun readResponse(conn: HttpURLConnection): String {
        val code = conn.responseCode
        val stream = if (code >= 400) conn.errorStream else conn.inputStream
        val body = stream?.let { readAll(it) } ?: ""
        if (code >= 400) throw ApiException(code, body)
        return body
    }

    private fun readAll(inp: InputStream): String =
        inp.bufferedReader(StandardCharsets.UTF_8).use { it.readText() }
}
