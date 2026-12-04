package org.movinite.admin.ui.screens

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.Login
import androidx.compose.material.icons.filled.Logout
import androidx.compose.material.icons.filled.Mail
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.filled.VpnKey
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import org.movinite.admin.AppContainer
import org.movinite.admin.data.ActivityFormat
import org.movinite.admin.data.ActivityTabs
import org.movinite.admin.data.ShareInvite
import org.movinite.admin.ui.*
import org.movinite.admin.ui.theme.LocalMsColors

private fun arr(o: JSONObject?, vararg keys: String): JSONArray {
    if (o == null) return JSONArray()
    for (k in keys) o.optJSONArray(k)?.let { return it }
    return JSONArray()
}
private fun listOfObj(a: JSONArray) = (0 until a.length()).mapNotNull { a.optJSONObject(it) }

@Composable
private fun FetchColumn(container: AppContainer, path: String, tick: Int, empty: String, reload: () -> Unit = {}, content: @Composable (Any) -> Unit) {
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var raw by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(tick, path) {
        loading = true; error = null
        try { raw = withContext(Dispatchers.IO) { container.api.getText(path) } } catch (e: Exception) { error = e.message } finally { loading = false }
    }
    MsState(loading, error, empty, reload) {
        val t = raw?.trim().orEmpty()
        val data: Any = when {
            t.startsWith("[") -> JSONArray(t)
            t.startsWith("{") -> JSONObject(t)
            else -> JSONObject()
        }
        if (t.isEmpty() || t == "[]" || t == "{}") {
            MsMeta(empty)
        } else content(data)
    }
}

@Composable
fun LibrariesScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var add by remember { mutableStateOf(false) }
    var name by remember { mutableStateOf("") }
    var path by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("movies") }
    var err by remember { mutableStateOf<String?>(null) }
    Box(Modifier.fillMaxSize()) {
        FetchColumn(container, "/api/libraries", tick, "No libraries yet. Add one to get started.") { data ->
            val libs = when (data) {
                is JSONArray -> listOfObj(data)
                is JSONObject -> listOfObj(data.optJSONArray("libraries") ?: JSONArray())
                else -> emptyList()
            }
            LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), contentPadding = PaddingValues(bottom = 96.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (libs.isEmpty()) item { MsCard { MsMeta("No libraries yet. Add one to get started.") } }
                items(libs, key = { it.opt("id") ?: it.optString("path") }) { l ->
                    val st = l.optJSONObject("scan")
                    val busy = st?.optString("state") in listOf("scanning", "queued")
                    MsCard {
                        MsTitle(l.optString("name"))
                        MsMeta(listOf(l.optString("kind"), "${l.optInt("item_count")} items", l.optString("path")).filter { it.isNotBlank() }.joinToString(" · "))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                            MsPill(if (busy) "Scanning" else "Idle", if (busy) "warn" else "ok")
                            MsGhost("Scan") {
                                scope.launch {
                                    try { withContext(Dispatchers.IO) { container.api.post("/api/libraries/${l.optInt("id")}/scan") }; reload() } catch (_: Exception) {}
                                }
                            }
                        }
                    }
                }
            }
        }
        FloatingActionButton(
            onClick = { add = true },
            modifier = Modifier.align(Alignment.BottomEnd).padding(end = 20.dp, bottom = 20.dp).semantics { contentDescription = "Add library" },
            containerColor = org.movinite.admin.ui.theme.LocalMsColors.current.accFill,
            contentColor = org.movinite.admin.ui.theme.LocalMsColors.current.onAcc,
        ) { Icon(Icons.Default.Add, contentDescription = "Add library") }
    }
    if (add) {
        AlertDialog(
            onDismissRequest = { add = false },
            title = { Text("Add library") },
            text = {
                Column {
                    MsField("Name", name, { name = it })
                    MsField("Kind (movies, tv, music, other)", kind, { kind = it })
                    MsField("Path on the server", path, { path = it })
                    if (!err.isNullOrBlank()) Text(err!!, color = org.movinite.admin.ui.theme.LocalMsColors.current.bad)
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    scope.launch {
                        try {
                            withContext(Dispatchers.IO) {
                                container.api.post("/api/libraries", JSONObject().put("name", name).put("kind", kind).put("path", path))
                            }
                            add = false; name = ""; path = ""; reload()
                        } catch (e: Exception) { err = e.message }
                    }
                }) { Text("Add") }
            },
            dismissButton = { TextButton(onClick = { add = false }) { Text("Cancel") } },
        )
    }
}

@Composable
fun UsersScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var invite by remember { mutableStateOf(false) }
    var email by remember { mutableStateOf("") }
    var role by remember { mutableStateOf("view") }
    var err by remember { mutableStateOf<String?>(null) }
    FetchColumn(container, "/api/users", tick, "No users yet.") { data ->
        val users = when (data) {
            is JSONArray -> listOfObj(data)
            is JSONObject -> listOfObj(data.optJSONArray("users") ?: JSONArray())
            else -> emptyList()
        }
        var invites by remember { mutableStateOf(listOf<JSONObject>()) }
        LaunchedEffect(tick) {
            try {
                val raw = withContext(Dispatchers.IO) { container.api.getText("/api/invites") }
                val t = raw.trim()
                val arr = if (t.startsWith("[")) JSONArray(t) else JSONObject(t).optJSONArray("invites") ?: JSONArray()
                invites = listOfObj(arr)
            } catch (_: Exception) {}
        }
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                MsSectionTitle("People on this server")
                MsBtn("Invite") { invite = true }
            } }
            item { MsCard {
                if (users.isEmpty()) MsMeta("No users yet.")
                users.forEach { u ->
                    val r = u.optString("role").ifEmpty { if (u.optBoolean("is_admin")) "admin" else "view" }
                    val label = when (r) { "admin" -> "Admin"; "download" -> "Viewer + DL"; else -> "Viewer" }
                    MsRow(u.optString("username"), if (u.optBoolean("disabled") || u.optString("disabled_at").isNotBlank()) "Turned off" else r) {
                        MsPill(label, if (r == "admin") "acc" else "neutral")
                    }
                }
            } }
            if (invites.isNotEmpty()) item { MsCard {
                MsKicker("Pending invites")
                invites.forEach { i ->
                    MsRow(i.optString("email").ifEmpty { "Invite" }, i.optString("role") + " · " + i.optString("status")) {
                        MsGhost("Revoke") {
                            scope.launch {
                                try { withContext(Dispatchers.IO) { container.api.delete("/api/invites/${i.optInt("id")}") }; reload() } catch (_: Exception) {}
                            }
                        }
                    }
                }
            } }
        }
    }
    if (invite) {
        AlertDialog(
            onDismissRequest = { invite = false },
            title = { Text("Invite someone") },
            text = {
                Column {
                    MsField("Email", email, { email = it })
                    MsField("Role (view, download, admin)", role, { role = it })
                    if (!err.isNullOrBlank()) Text(err!!, color = LocalMsColors.current.bad)
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    scope.launch {
                        try {
                            withContext(Dispatchers.IO) {
                                container.api.post("/api/invites", JSONObject().put("email", email).put("role", role))
                            }
                            invite = false; email = ""; reload()
                        } catch (e: Exception) { err = e.message }
                    }
                }) { Text("Send") }
            },
            dismissButton = { TextButton(onClick = { invite = false }) { Text("Cancel") } },
        )
    }
}

@Composable
fun SharingScreen(container: AppContainer, tick: Int, onInvite: () -> Unit, onAdd: () -> Unit, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    FetchColumn(container, "/api/sharing", tick, "You are not sharing any libraries yet.") { data ->
        val d = data as? JSONObject ?: JSONObject()
        val me = d.optJSONObject("me") ?: JSONObject()
        val peers = listOfObj(d.optJSONArray("peers") ?: JSONArray())
        val remotes = listOfObj(d.optJSONArray("remote") ?: d.optJSONArray("remotes") ?: JSONArray())
        val pending = listOfObj(d.optJSONArray("codes") ?: JSONArray()).filter { ShareInvite.isPending(it.optString("status")) }
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { MsCard {
                MsKicker("This server")
                MsTitle(me.optString("name").ifEmpty { d.optString("name").ifEmpty { container.sessions.active()?.label() ?: "Server" } })
                MsMeta(container.sessions.active()?.host() ?: me.optString("url"))
            } }
            item { Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                MsSectionTitle("Libraries I share", Modifier.weight(1f).padding(end = 8.dp))
                MsBtn("Invite a server", onClick = onInvite)
            } }
            if (peers.isEmpty()) item { MsCard { MsMeta("You are not sharing any libraries yet.") } }
            items(peers, key = { it.opt("id") ?: it.optString("name") }) { p ->
                MsCard {
                    MsTitle(p.optString("name").ifEmpty { "Server" })
                    MsMeta(p.optString("status").ifEmpty { "active" })
                    Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        MsGhost("Stop sharing", danger = true) {
                            scope.launch {
                                try { withContext(Dispatchers.IO) { container.api.post("/api/sharing/peers/${p.optInt("id")}/stop") }; reload() } catch (_: Exception) {}
                            }
                        }
                    }
                }
            }
            if (pending.isNotEmpty()) item { MsCard {
                MsKicker("Unused share links")
                pending.forEach { c ->
                    val libs = listOfObj(c.optJSONArray("libraries") ?: JSONArray()).joinToString(", ") { it.optString("name") }
                    val left = if (c.optLong("expires_at") > 0)
                        ShareInvite.remainingLabel(c.optLong("expires_at"), System.currentTimeMillis() / 1000) else ""
                    MsRow(libs.ifBlank { c.optString("email").ifEmpty { "Share link" } }, left) {
                        MsGhost("Revoke", danger = true) {
                            scope.launch {
                                try { withContext(Dispatchers.IO) { container.api.delete("/api/sharing/codes/${c.optInt("id")}") }; reload() } catch (_: Exception) {}
                            }
                        }
                    }
                }
            } }
            item { Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                MsSectionTitle("Shared with me", Modifier.weight(1f).padding(end = 8.dp))
                MsGhost("Add a shared server", onClick = onAdd)
            } }
            if (remotes.isEmpty()) item { MsCard { MsMeta("No libraries are shared with you.") } }
            items(remotes, key = { it.opt("id") ?: it.optString("name") }) { r ->
                MsCard {
                    MsTitle(r.optString("name"))
                    MsMeta(listOf(r.optString("peer_name"), "${r.optInt("item_count")} titles", if (r.optBoolean("online")) "online" else "offline").filter { it.isNotBlank() }.joinToString(" · "))
                    MsGhost("Sync now") {
                        scope.launch {
                            try { withContext(Dispatchers.IO) { container.api.post("/api/sharing/remote/${r.optInt("id")}/sync") }; reload() } catch (_: Exception) {}
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun InviteServerScreen(container: AppContainer, tick: Int, onDone: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var libs by remember { mutableStateOf(listOf<JSONObject>()) }
    var picked by remember { mutableStateOf(setOf<Int>()) }
    var perms by remember { mutableStateOf(ShareInvite.DEFAULT_PERMS) }
    var quality by remember { mutableStateOf(ShareInvite.DEFAULT_MAX_QUALITY) }
    var err by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<JSONObject?>(null) }
    var copied by remember { mutableStateOf(false) }
    LaunchedEffect(tick) {
        try {
            val d = withContext(Dispatchers.IO) { container.api.getJson("/api/sharing") }
            libs = ShareInvite.ownLibraries(listOfObj(d.optJSONArray("libraries") ?: JSONArray()))
        } catch (e: Exception) { err = e.message }
    }
    fun copyText(text: String) {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("MOXMUS share link", text))
        copied = true
    }
    fun shareText(text: String) {
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
            putExtra(Intent.EXTRA_SUBJECT, "MOXMUS share link")
        }
        ctx.startActivity(Intent.createChooser(send, "Share link"))
    }
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
        item { MsCard {
            MsMeta("Tick the libraries on this server that you want to share. Create a link, then add it on the other MOXMUS server (Settings → Sharing → Add a shared server, or the same page in the web UI). The other hoster does not need an account here. The link works once and expires in 48 hours.")
        } }
        item { MsCard {
            MsKicker("Libraries")
            if (libs.isEmpty()) MsMeta("No libraries on this server yet.")
            libs.forEach { l ->
                val id = l.optInt("id")
                MsCheckRow(l.optString("name").ifEmpty { "Library $id" }, id in picked, { on ->
                    picked = if (on) picked + id else picked - id
                })
            }
        } }
        item { MsCard {
            MsKicker("Permission")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (perms == "stream") MsBtn("Stream") {} else MsGhost("Stream") { perms = "stream" }
                if (perms == "download") MsBtn("Stream + Download") {} else MsGhost("Stream + Download") { perms = "download" }
            }
            Spacer(Modifier.height(10.dp))
            MsKicker("Max quality")
            Column(Modifier.padding(top = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("1080p", "720p").forEach { q ->
                        if (q == quality) MsBtn(q) {} else MsGhost(q) { quality = q }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("480p", "original").forEach { q ->
                        val lab = if (q == "original") "Original / 4K" else q
                        if (q == quality) MsBtn(lab) {} else MsGhost(lab) { quality = q }
                    }
                }
            }
        } }
        if (!err.isNullOrBlank()) item { Text(err!!, color = LocalMsColors.current.bad) }
        item {
            MsBtn(
                if (busy) "Creating…" else "Create share link",
                modifier = Modifier.fillMaxWidth(),
                enabled = !busy && picked.isNotEmpty(),
            ) {
                scope.launch {
                    busy = true; err = null; result = null; copied = false
                    try {
                        val r = withContext(Dispatchers.IO) {
                            container.api.post("/api/sharing/codes", ShareInvite.createBody(picked.toList(), perms, quality))
                        }
                        result = r
                    } catch (e: Exception) { err = e.message } finally { busy = false }
                }
            }
        }
        result?.let { r ->
            val link = r.optString("link")
            val code = r.optString("code")
            val expiry = if (r.optLong("expires_at") > 0)
                ShareInvite.remainingLabel(r.optLong("expires_at"), System.currentTimeMillis() / 1000)
            else "Expires in 48 hours and can be used once"
            val blob = ShareInvite.shareText(link, code, expiry)
            item { MsCard {
                MsKicker("Send this to the other server")
                if (code.isNotBlank()) MsTitle(ShareInvite.displayCode(code))
                if (link.isNotBlank()) MsMeta(link)
                MsMeta(expiry)
                if (r.optString("fingerprint").isNotBlank()) MsMeta("This server's fingerprint is ${r.optString("fingerprint")}")
                if (copied) MsMeta("Copied.")
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    MsBtn("Copy link", desc = "Copy link") { copyText(if (link.isNotBlank()) link else blob) }
                    MsGhost("Copy code") { copyText(ShareInvite.displayCode(code).ifBlank { blob }) }
                    MsGhost("Share") { shareText(blob) }
                }
                Spacer(Modifier.height(8.dp))
                MsGhost("Done", modifier = Modifier.fillMaxWidth(), onClick = onDone)
            } }
        }
    }
}

@Composable
fun AddShareScreen(container: AppContainer, hintCode: String?, onDone: () -> Unit) {
    val hint = hintCode.orEmpty()
    var link by remember { mutableStateOf(if (ShareInvite.looksLikeLink(hint)) hint else "") }
    var url by remember { mutableStateOf("") }
    var code by remember { mutableStateOf(if (!ShareInvite.looksLikeLink(hint)) hint else "") }
    var err by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var preview by remember { mutableStateOf<JSONObject?>(null) }
    val scope = rememberCoroutineScope()
    val myUrl = container.sessions.active()?.url.orEmpty()
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
        item { MsCard {
            MsMeta("Paste the share link from the other hoster. You can also type their server address and the code. They don't need an account on your server.")
            Spacer(Modifier.height(8.dp))
            MsField("Share link", link, { link = it; preview = null })
            MsMeta("or")
            Spacer(Modifier.height(8.dp))
            MsField("Other server's address", url, { url = it; preview = null })
            MsField("Share code", code, { code = it; preview = null })
            if (!err.isNullOrBlank()) Text(err!!, color = LocalMsColors.current.bad)
        } }
        val parsed = ShareInvite.parsePaste(link, url, code)
        item {
            MsBtn(
                if (busy) "Checking…" else "Continue",
                modifier = Modifier.fillMaxWidth(),
                enabled = !busy && (parsed.canPreview() || link.isNotBlank() || (url.isNotBlank() && code.isNotBlank())),
            ) {
                scope.launch {
                    busy = true; err = null; preview = null
                    try {
                        if (!parsed.canPreview() && !ShareInvite.looksLikeLink(link)) {
                            err = ShareInvite.missingPasteMessage()
                        } else {
                            val r = withContext(Dispatchers.IO) { container.api.post("/api/sharing/accept", ShareInvite.acceptPreviewBody(parsed)) }
                            preview = r
                        }
                    } catch (e: Exception) { err = e.message } finally { busy = false }
                }
            }
        }
        preview?.let { r ->
            val hello = r.optJSONObject("hello") ?: JSONObject()
            val offered = listOfObj(hello.optJSONArray("offered") ?: JSONArray())
                .joinToString(", ") { it.optString("name") + if (it.has("item_count")) " (${it.optInt("item_count")})" else "" }
            val who = listOf(hello.optString("shared_by"), hello.optString("name").ifEmpty { "Other server" }).filter { it.isNotBlank() }.joinToString(" at ")
            item { MsCard {
                MsTitle(who)
                MsMeta(if (offered.isNotBlank()) "Wants to share: $offered" else "No libraries listed.")
                if (hello.optString("fingerprint").isNotBlank()) MsMeta("Fingerprint ${hello.optString("fingerprint")}")
                Spacer(Modifier.height(8.dp))
                MsBtn(if (busy) "Adding…" else "Add to my server", modifier = Modifier.fillMaxWidth(), enabled = !busy) {
                    scope.launch {
                        busy = true; err = null
                        try {
                            withContext(Dispatchers.IO) {
                                container.api.post(
                                    "/api/sharing/accept",
                                    ShareInvite.acceptConfirmBody(parsed, myUrl, r.optString("url").ifBlank { null }, r.optString("code").ifBlank { null }),
                                )
                            }
                            onDone()
                        } catch (e: Exception) { err = e.message } finally { busy = false }
                    }
                }
            } }
        }
    }
}

@Composable
fun TranscodingScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    FetchColumn(container, "/api/hw", tick, "No video card information yet.") { data ->
        val d = data as? JSONObject ?: JSONObject()
        var settings by remember { mutableStateOf(JSONObject()) }
        LaunchedEffect(tick) {
            try { settings = withContext(Dispatchers.IO) { container.api.getJson("/api/settings") } } catch (_: Exception) {}
        }
        val mode = d.optString("mode").ifEmpty { "auto" }
        val modes = listOf("auto" to "Auto", "qsv" to "Intel", "vaapi" to "VAAPI", "nvenc" to "NVIDIA", "off" to "Off")
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { MsCard {
                MsKicker("Hardware")
                MsTitle("Mode")
                MsMeta("Use a video card when one is found")
                Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    modes.forEach { (k, lab) ->
                        if (k == mode) MsBtn(lab) {} else MsGhost(lab) {
                            scope.launch {
                                try { withContext(Dispatchers.IO) { container.api.put("/api/hw", JSONObject().put("mode", k)) }; reload() } catch (_: Exception) {}
                            }
                        }
                    }
                }
                MsRow("Max at once", d.opt("max_transcodes")?.toString() ?: "—")
            } }
            item { MsCard {
                MsKicker("Detected video cards")
                val cards = listOfObj(d.optJSONArray("cards") ?: d.optJSONArray("devices") ?: JSONArray())
                if (cards.isEmpty()) MsMeta("None found. Scan to look again.")
                cards.forEach { card -> MsRow(card.optString("name").ifEmpty { card.optString("label") }, card.optString("method")) }
                MsGhost("Scan") {
                    scope.launch {
                        try { withContext(Dispatchers.IO) { container.api.post("/api/hw/scan") }; reload() } catch (_: Exception) {}
                    }
                }
            } }
            item { MsCard {
                var hdr by remember { mutableStateOf(settings.optBoolean("hdr_tonemap")) }
                MsToggle("HDR to SDR tone mapping", "GPU only, for HDR10 / HLG transcodes", hdr) { v ->
                    hdr = v
                    scope.launch { try { withContext(Dispatchers.IO) { container.api.put("/api/settings", JSONObject().put("hdr_tonemap", v)) } } catch (_: Exception) {} }
                }
                MsRow("Opening-clip cache", "${settings.opt("prefetch_cache_gb") ?: "—"} GB")
                MsRow("Seek-bar thumbnails", "${settings.opt("trickplay_cache_gb") ?: "—"} GB")
            } }
            item { MsCard {
                MsKicker("Streams right now")
                val streams = listOfObj(d.optJSONArray("streams") ?: d.optJSONArray("active") ?: JSONArray())
                if (streams.isEmpty()) MsMeta("None")
                streams.forEach { t -> MsRow(t.optString("title"), t.optString("profile") + " · " + t.optString("encoder")) }
            } }
        }
    }
}

private fun activityIcon(name: String) = when (name) {
    "play" -> Icons.Default.PlayArrow
    "stop" -> Icons.Default.Stop
    "in" -> Icons.Default.Login
    "out" -> Icons.Default.Logout
    "warn" -> Icons.Default.Warning
    "key" -> Icons.Default.VpnKey
    "mail" -> Icons.Default.Mail
    "user" -> Icons.Default.Person
    "lib" -> Icons.Default.Folder
    "dl" -> Icons.Default.Download
    "share" -> Icons.Default.Share
    else -> Icons.Default.Settings
}

@Composable
internal fun ActivityRowCard(row: ActivityFormat.Row, onStop: (() -> Unit)? = null) {
    val c = LocalMsColors.current
    MsCard {
        Row(
            Modifier.fillMaxWidth().semantics { contentDescription = row.talkBack() },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                activityIcon(row.icon),
                contentDescription = null,
                tint = c.acc2,
                modifier = Modifier.size(22.dp).padding(end = 2.dp),
            )
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                MsTitle(row.headline())
                if (row.subtitle().isNotBlank()) MsMeta(row.subtitle())
            }
            if (onStop != null) {
                MsGhost("Stop", danger = true, onClick = onStop)
            }
        }
    }
}

@Composable
fun ActivityScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var tab by remember { mutableStateOf("now") }
    var recentRaw by remember { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(tick) {
        recentRaw = try {
            withContext(Dispatchers.IO) { container.api.getJson("/api/settings/dashboard") }
        } catch (_: Exception) {
            try {
                val t = withContext(Dispatchers.IO) { container.api.getText("/api/admin/activity?limit=8") }
                when {
                    t.trim().startsWith("[") -> JSONObject().put("events", JSONArray(t))
                    t.trim().startsWith("{") -> JSONObject(t)
                    else -> JSONObject()
                }
            } catch (_: Exception) { JSONObject() }
        }
    }
    val clock = System.currentTimeMillis() / 1000
    val recentRows = ActivityFormat.recentRows(recentRaw ?: JSONObject(), clock)
    @Composable
    fun showRows(rows: List<ActivityFormat.Row>, empty: String, stop: Boolean) {
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            if (rows.isEmpty()) item { MsCard { MsMeta(empty) } }
            items(rows, key = { it.id + it.ts.toString() + it.action }) { row ->
                ActivityRowCard(row, onStop = if (stop) ({
                    scope.launch {
                        try {
                            withContext(Dispatchers.IO) { container.api.post("/api/admin/activity/stop", ActivityFormat.stopBody(row)) }
                            reload()
                        } catch (_: Exception) {}
                    }
                }) else null)
            }
        }
    }
    Column(
        Modifier
            .fillMaxSize()
            .padding(16.dp)
            .tabSwipe(
                onPrev = { ActivityTabs.prev(tab)?.let { tab = it } },
                onNext = { ActivityTabs.next(tab)?.let { tab = it } },
            )
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(bottom = 12.dp)) {
            ActivityTabs.ids.zip(ActivityTabs.labels).forEach { (k, lab) ->
                if (tab == k) MsBtn(lab) { tab = k } else MsGhost(lab) { tab = k }
            }
        }
        when (tab) {
            "recent" -> showRows(recentRows, "Nothing yet.", stop = false)
            "now" -> {
                FetchColumn(container, "/api/admin/activity/now", tick, "No one is watching right now.", reload) { data ->
                    val now = System.currentTimeMillis() / 1000
                    showRows(
                        ActivityFormat.nowStreams(data).map { ActivityFormat.formatNow(it, now) },
                        "No one is watching right now.",
                        stop = true,
                    )
                }
            }
            else -> {
                FetchColumn(container, "/api/admin/activity?limit=80", tick, "No activity yet.", reload) { data ->
                    val now = System.currentTimeMillis() / 1000
                    showRows(
                        ActivityFormat.collapse(ActivityFormat.historyEvents(data), now),
                        "No activity yet.",
                        stop = false,
                    )
                }
            }
        }
    }
}

@Composable
fun SystemScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    FetchColumn(container, "/api/system", tick, "Could not load system status.") { data ->
        val sys = data as? JSONObject ?: JSONObject()
        var settings by remember { mutableStateOf(JSONObject()) }
        var reports by remember { mutableStateOf(listOf<JSONObject>()) }
        LaunchedEffect(tick) {
            try { settings = withContext(Dispatchers.IO) { container.api.getJson("/api/settings") } } catch (_: Exception) {}
            try {
                val raw = withContext(Dispatchers.IO) { container.api.getJson("/api/playback/reports?limit=30") }
                reports = listOfObj(raw.optJSONArray("reports") ?: JSONArray())
            } catch (_: Exception) {}
        }
        var statusAll by remember { mutableStateOf(settings.optBoolean("status_all_users")) }
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { MsCard {
                MsKicker("Server")
                @Composable fun row(k: String, v: String) { MsRow(k, v) }
                row("Version", sys.optString("version"))
                row("ffmpeg", sys.optString("ffmpeg"))
                row("Free space", "${sys.opt("data_disk_free_gb") ?: "—"} GB")
                row("Libraries / items", "${sys.opt("libraries") ?: "—"} / ${sys.opt("items") ?: "—"}")
                row("Share mounts", if (sys.optBoolean("mount_helper")) "Helper installed" else "Not installed")
            } }
            item { MsCard {
                MsToggle("Show status to all users", "CPU and memory in the player's top bar. Off: admins only.", statusAll) { v ->
                    statusAll = v
                    scope.launch { try { withContext(Dispatchers.IO) { container.api.put("/api/settings", JSONObject().put("status_all_users", v)) } } catch (_: Exception) {} }
                }
            } }
            item { MsCard {
                MsKicker("Playback problems")
                if (reports.isEmpty()) {
                    MsMeta("Nothing reported. Good.")
                } else reports.forEach { r ->
                    MsRow(r.optString("title"), listOf(r.optString("user"), r.optString("mode"), "${r.optInt("stalls")} stalls").filter { it.isNotBlank() }.joinToString(" · "))
                }
            } }
        }
    }
}
