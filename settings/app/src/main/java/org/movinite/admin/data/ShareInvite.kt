package org.movinite.admin.data

import org.json.JSONArray
import org.json.JSONObject

/**
 * Pure helpers for hoster-to-hoster library share codes.
 * Create the code on the server that owns the libraries (POST /api/sharing/codes).
 * Redeem it on the other server (POST /api/sharing/accept) by pasting the link,
 * or that server's address plus the code. A code works once and lasts 48 hours.
 */
object ShareInvite {
    const val DEFAULT_TTL_HOURS = 48
    const val DEFAULT_PERMS = "stream"
    const val DEFAULT_MAX_QUALITY = "1080p"
    val QUALITIES = listOf("1080p", "720p", "480p", "original")

    data class ParsedLink(
        val url: String = "",
        val code: String = "",
        val fingerprint: String = "",
        val link: String = "",
    ) {
        fun canPreview(): Boolean = url.isNotBlank() && code.isNotBlank()
    }

    fun normalizeCode(code: String): String =
        code.trim().uppercase().replace(" ", "").replace("-", "")

    fun displayCode(code: String): String {
        val c = normalizeCode(code)
        return if (c.length == 12) "%s-%s-%s".format(c.substring(0, 4), c.substring(4, 8), c.substring(8, 12)) else c
    }

    fun looksLikeLink(s: String): Boolean {
        val t = s.trim()
        if (t.isEmpty()) return false
        val lower = t.lowercase()
        return lower.startsWith("http://") || lower.startsWith("https://") || "/#/share/" in lower || "/share/" in lower
    }

    fun parseShareLink(raw: String): ParsedLink {
        val t = raw.trim()
        if (t.isEmpty()) return ParsedLink()
        val hash = t.indexOf('#')
        val before = if (hash >= 0) t.substring(0, hash) else t
        val frag = if (hash >= 0) t.substring(hash + 1) else ""
        var url = Regex("^(https?://[^/?#]+)", RegexOption.IGNORE_CASE).find(before)?.groupValues?.get(1).orEmpty()
        var code = ""
        var fp = ""
        if ("/share/" in frag) {
            val tail = frag.substringAfter("/share/")
            code = normalizeCode(tail.substringBefore('?').substringBefore('&'))
            if ('?' in tail) fp = queryParam(tail.substringAfter('?'), "fp")
        }
        val qIdx = before.indexOf('?')
        if (qIdx >= 0) {
            val qs = before.substring(qIdx + 1)
            val c = queryParam(qs, "c")
            if (c.isNotBlank()) code = normalizeCode(c)
            val f = queryParam(qs, "fp")
            if (f.isNotBlank()) fp = f
        }
        val path = try {
            val noScheme = before.substringAfter("://", missingDelimiterValue = before)
            val afterHost = noScheme.substringAfter('/', missingDelimiterValue = "")
            "/" + afterHost.substringBefore('?')
        } catch (_: Exception) { "" }
        if ("/share/" in path) {
            val tail = path.substringAfter("/share/")
            if (tail.isNotBlank()) code = normalizeCode(tail)
        }
        return ParsedLink(url = url, code = code, fingerprint = fp, link = t)
    }

    fun parsePaste(linkOrCombined: String, url: String = "", code: String = ""): ParsedLink {
        val typedUrl = url.trim().trimEnd('/')
        val typedCode = normalizeCode(code)
        val field = linkOrCombined.trim()
        if (looksLikeLink(field)) {
            val parsed = parseShareLink(field)
            return parsed.copy(
                url = parsed.url.ifBlank { typedUrl },
                code = parsed.code.ifBlank { typedCode },
                fingerprint = parsed.fingerprint,
                link = field,
            )
        }
        // A pasted code in the link field, or separate url + code.
        val pastedCode = if (field.isNotBlank()) normalizeCode(field) else typedCode
        return ParsedLink(url = typedUrl, code = pastedCode, link = "")
    }

    fun ownLibraries(rows: List<JSONObject>): List<JSONObject> =
        rows.filter { it.optInt("id", 0) > 0 }

    fun createBody(libraryIds: List<Int>, perms: String = DEFAULT_PERMS, maxQuality: String = DEFAULT_MAX_QUALITY): JSONObject {
        val ids = libraryIds.filter { it > 0 }
        val p = if (perms == "download" || perms == "stream+download") "download" else "stream"
        val q = if (maxQuality.lowercase() in QUALITIES) maxQuality.lowercase() else DEFAULT_MAX_QUALITY
        return JSONObject()
            .put("libraries", JSONArray(ids))
            .put("perms", p)
            .put("max_quality", q)
    }

    fun acceptPreviewBody(parsed: ParsedLink): JSONObject {
        val body = JSONObject()
        if (parsed.link.isNotBlank() && looksLikeLink(parsed.link)) body.put("link", parsed.link)
        if (parsed.url.isNotBlank()) body.put("url", parsed.url)
        if (parsed.code.isNotBlank()) body.put("code", parsed.code)
        if (parsed.fingerprint.isNotBlank()) body.put("expect_fp", parsed.fingerprint)
        return body
    }

    fun acceptConfirmBody(parsed: ParsedLink, myUrl: String, previewUrl: String? = null, previewCode: String? = null): JSONObject {
        val body = acceptPreviewBody(parsed)
        if (!previewUrl.isNullOrBlank()) body.put("url", previewUrl)
        if (!previewCode.isNullOrBlank()) body.put("code", previewCode)
        body.put("confirm", true)
        if (myUrl.isNotBlank()) body.put("my_url", myUrl.trim().trimEnd('/'))
        return body
    }

    fun missingPasteMessage(): String =
        "Paste the share link, or the other server's address and the code"

    fun remainingLabel(expiresAtEpochSec: Long, nowEpochSec: Long): String {
        val sec = expiresAtEpochSec - nowEpochSec
        if (sec <= 0) return "Expired"
        val hours = sec / 3600
        val days = hours / 24
        // Prefer hours around the default 48-hour TTL so the UI matches the web copy.
        val core = when {
            hours in 2L..59L -> "Expires in $hours hours"
            days >= 2 -> "Expires in $days days"
            days == 1L -> "Expires in 1 day"
            hours == 1L -> "Expires in 1 hour"
            else -> "Expires in ${(sec / 60).coerceAtLeast(1)} minutes"
        }
        return "$core and can be used once"
    }

    fun shareText(link: String, code: String, expiry: String): String {
        val bits = mutableListOf<String>()
        if (link.isNotBlank()) bits.add(link)
        if (code.isNotBlank()) bits.add("Code: ${displayCode(code)}")
        if (expiry.isNotBlank()) bits.add(expiry)
        return bits.joinToString("\n")
    }

    fun isPending(status: String): Boolean = status.equals("pending", ignoreCase = true)

    private fun queryParam(qs: String, key: String): String {
        qs.split("&").forEach { part ->
            val i = part.indexOf('=')
            val k = if (i < 0) part else part.substring(0, i)
            if (k == key) return if (i < 0) "" else part.substring(i + 1)
        }
        return ""
    }
}
