package org.movinite.admin

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.movinite.admin.data.ShareInvite

class ShareInviteTest {
    @Test
    fun displayCodeGroupsTwelveChars() {
        assertEquals("7K3Q-M9PX-2TQA", ShareInvite.displayCode("7k3qm9px2tqa"))
        assertEquals("7K3Q-M9PX-2TQA", ShareInvite.displayCode("7K3Q-M9PX-2TQA"))
        assertEquals(ShareInvite.normalizeCode("7K3Q-M9PX-2TQA"), "7K3QM9PX2TQA")
    }

    @Test
    fun parseHashShareLinkExtractsOriginAndCode() {
        val p = ShareInvite.parseShareLink("https://media.example.com/#/share/7K3Q-M9PX-2TQA")
        assertEquals("https://media.example.com", p.url)
        assertEquals("7K3QM9PX2TQA", p.code)
        assertTrue(p.canPreview())
        assertTrue(ShareInvite.looksLikeLink("https://media.example.com/#/share/7K3Q-M9PX-2TQA"))
    }

    @Test
    fun parseShareLinkWithFingerprintQuery() {
        val p = ShareInvite.parseShareLink("https://media.example.com/#/share/7K3QM9PX2TQA?fp=MOVI-ABCD")
        assertEquals("https://media.example.com", p.url)
        assertEquals("7K3QM9PX2TQA", p.code)
        assertEquals("MOVI-ABCD", p.fingerprint)
    }

    @Test
    fun parsePasteAcceptsUrlAndCodeSeparately() {
        val p = ShareInvite.parsePaste("", "https://movies.example.com", "7K3Q-M9PX-2TQA")
        assertEquals("https://movies.example.com", p.url)
        assertEquals("7K3QM9PX2TQA", p.code)
        assertTrue(p.canPreview())
        assertFalse(ShareInvite.looksLikeLink("7K3Q-M9PX-2TQA"))
    }

    @Test
    fun parsePasteOfCodeOnlyCannotPreview() {
        val p = ShareInvite.parsePaste("7K3Q-M9PX-2TQA")
        assertEquals("7K3QM9PX2TQA", p.code)
        assertEquals("", p.url)
        assertFalse(p.canPreview())
        assertEquals(
            "Paste the share link, or the other server's address and the code",
            ShareInvite.missingPasteMessage(),
        )
    }

    @Test
    fun createBodyDropsSharedWithMeIdsAndMapsDownload() {
        val body = ShareInvite.createBody(listOf(3, -7, 0, 5), "stream+download", "original")
        val ids = body.getJSONArray("libraries")
        assertEquals(2, ids.length())
        assertEquals(3, ids.getInt(0))
        assertEquals(5, ids.getInt(1))
        assertEquals("download", body.getString("perms"))
        assertEquals("original", body.getString("max_quality"))
    }

    @Test
    fun ownLibrariesKeepsOnlyPositiveIds() {
        val rows = listOf(
            JSONObject().put("id", 4).put("name", "Movies"),
            JSONObject().put("id", -2).put("name", "Shared in"),
            JSONObject().put("id", 0).put("name", "Zero"),
        )
        val own = ShareInvite.ownLibraries(rows)
        assertEquals(1, own.size)
        assertEquals("Movies", own[0].getString("name"))
    }

    @Test
    fun acceptPreviewAndConfirmBodies() {
        val parsed = ShareInvite.parseShareLink("https://media.example.com/#/share/7K3Q-M9PX-2TQA")
        val preview = ShareInvite.acceptPreviewBody(parsed)
        assertEquals("https://media.example.com/#/share/7K3Q-M9PX-2TQA", preview.getString("link"))
        assertFalse(preview.has("confirm"))
        val confirm = ShareInvite.acceptConfirmBody(parsed, "https://movies.example.com", parsed.url, "7K3Q-M9PX-2TQA")
        assertTrue(confirm.getBoolean("confirm"))
        assertEquals("https://movies.example.com", confirm.getString("my_url"))
        assertEquals("https://media.example.com", confirm.getString("url"))
        assertEquals("7K3Q-M9PX-2TQA", confirm.getString("code"))
    }

    @Test
    fun remainingLabelAndShareText() {
        val now = 1_000_000L
        assertEquals("Expires in 48 hours and can be used once", ShareInvite.remainingLabel(now + 48 * 3600, now))
        assertEquals("Expired", ShareInvite.remainingLabel(now - 1, now))
        val text = ShareInvite.shareText(
            "https://media.example.com/#/share/7K3Q-M9PX-2TQA",
            "7K3QM9PX2TQA",
            "Expires in 48 hours and can be used once",
        )
        assertTrue(text.contains("https://media.example.com/#/share/7K3Q-M9PX-2TQA"))
        assertTrue(text.contains("Code: 7K3Q-M9PX-2TQA"))
        assertTrue(text.contains("48 hours"))
    }

    @Test
    fun pendingStatusFilter() {
        assertTrue(ShareInvite.isPending("pending"))
        assertFalse(ShareInvite.isPending("used"))
        assertFalse(ShareInvite.isPending("expired"))
        val codes = JSONArray().put(JSONObject().put("status", "pending")).put(JSONObject().put("status", "used"))
        val pending = (0 until codes.length()).map { codes.getJSONObject(it) }.filter { ShareInvite.isPending(it.optString("status")) }
        assertEquals(1, pending.size)
    }
}
