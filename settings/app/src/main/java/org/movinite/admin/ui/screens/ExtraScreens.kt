package org.movinite.admin.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import org.movinite.admin.AppContainer
import org.movinite.admin.ui.*
import org.movinite.admin.ui.theme.LocalMsColors

@Composable
fun MetadataScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var settings by remember { mutableStateOf(JSONObject()) }
    var libs by remember { mutableStateOf(listOf<JSONObject>()) }
    var key by remember { mutableStateOf("") }
    var lang by remember { mutableStateOf("en-US") }
    var enabled by remember { mutableStateOf(true) }
    var msg by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    LaunchedEffect(tick) {
        loading = true
        try {
            settings = withContext(Dispatchers.IO) { container.api.getJson("/api/settings") }
            lang = settings.optString("tmdb_language").ifEmpty { "en-US" }
            enabled = settings.optBoolean("tmdb_enabled", true)
            val raw = withContext(Dispatchers.IO) { container.api.getText("/api/libraries") }
            val arr = if (raw.trim().startsWith("[")) JSONArray(raw) else JSONObject(raw).optJSONArray("libraries") ?: JSONArray()
            libs = (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
                .filter { it.optString("kind") in setOf("movies", "tv") }
        } catch (e: Exception) { msg = e.message } finally { loading = false }
    }
    MsState(loading, null) {
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { MsCard {
                MsKicker("TMDB")
                MsMeta("Paste an API key or read-access token from themoviedb.org. Without a key, titles come from file names.")
                MsField("API key or token", key, { key = it }, password = true)
                MsField("Language", lang, { lang = it })
                MsToggle("Use TMDB", "Turn off to show file names only. The key stays saved.", enabled) { enabled = it }
                if (!msg.isNullOrBlank()) androidx.compose.material3.Text(msg!!, color = LocalMsColors.current.bad)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    MsBtn("Save") {
                        scope.launch {
                            try {
                                val body = JSONObject().put("tmdb_language", lang).put("tmdb_enabled", enabled)
                                if (key.isNotBlank()) body.put("tmdb_key", key)
                                withContext(Dispatchers.IO) { container.api.put("/api/settings", body) }
                                msg = "Saved"; key = ""; reload()
                            } catch (e: Exception) { msg = e.message }
                        }
                    }
                    MsGhost("Test key") {
                        scope.launch {
                            try {
                                val body = JSONObject()
                                if (key.isNotBlank()) body.put("tmdb_key", key)
                                val r = withContext(Dispatchers.IO) { container.api.post("/api/settings/tmdb-test", body) }
                                msg = r.optString("message").ifEmpty { if (r.optBoolean("ok")) "Key works" else "Key failed" }
                            } catch (e: Exception) { msg = e.message }
                        }
                    }
                }
            } }
            item { MsCard {
                MsKicker("Libraries")
                if (libs.isEmpty()) MsMeta("No movie or TV libraries.")
                libs.forEach { l ->
                    MsRow(l.optString("name"), l.optString("kind")) {
                        MsGhost("Match missing") {
                            scope.launch {
                                try { withContext(Dispatchers.IO) { container.api.post("/api/libraries/${l.optInt("id")}/match-metadata") }; msg = "Match queued"; reload() } catch (e: Exception) { msg = e.message }
                            }
                        }
                    }
                }
            } }
        }
    }
}

@Composable
fun DownloadsScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf(JSONObject()) }
    var settings by remember { mutableStateOf(JSONObject()) }
    var loading by remember { mutableStateOf(true) }
    var err by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(tick) {
        loading = true
        try {
            data = withContext(Dispatchers.IO) { container.api.getJson("/api/admin/offline") }
            settings = withContext(Dispatchers.IO) { container.api.getJson("/api/settings/offline") }
        } catch (e: Exception) { err = e.message } finally { loading = false }
    }
    MsState(loading, err, onRetry = reload) {
        var enabled by remember { mutableStateOf(settings.optBoolean("enabled", settings.optBoolean("offline_enabled", true))) }
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { MsCard {
                MsKicker("Offline downloads")
                MsToggle("Allow offline downloads", "People with the download role can save titles in the player.", enabled) { v ->
                    enabled = v
                    scope.launch { try { withContext(Dispatchers.IO) { container.api.put("/api/settings/offline", JSONObject().put("enabled", v)) } } catch (_: Exception) {} }
                }
                MsRow("Titles per user", settings.opt("titles")?.toString() ?: settings.opt("max_titles")?.toString() ?: "—")
                MsRow("GB per user", settings.opt("gb")?.toString() ?: "—")
                MsRow("Devices per user", settings.opt("devices")?.toString() ?: "—")
            } }
        }
    }
}

@Composable
fun EmailScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf(JSONObject()) }
    var loading by remember { mutableStateOf(true) }
    var err by remember { mutableStateOf<String?>(null) }
    var publicUrl by remember { mutableStateOf("") }
    var serverName by remember { mutableStateOf("") }
    LaunchedEffect(tick) {
        loading = true
        try {
            data = withContext(Dispatchers.IO) { container.api.getJson("/api/settings/email") }
            publicUrl = data.optString("public_url")
            serverName = data.optString("server_name")
        } catch (e: Exception) { err = e.message } finally { loading = false }
    }
    MsState(loading, err, onRetry = reload) {
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { MsCard {
                MsKicker("Email")
                MsMeta(data.optString("status").ifEmpty { "Used for invites and password-reset links. You can also share a link yourself." })
                MsField("Public address", publicUrl, { publicUrl = it })
                MsField("Server name in emails", serverName, { serverName = it })
                MsBtn("Save") {
                    scope.launch {
                        try {
                            withContext(Dispatchers.IO) {
                                container.api.put("/api/settings/email", JSONObject().put("public_url", publicUrl).put("server_name", serverName))
                            }
                            reload()
                        } catch (e: Exception) { err = e.message }
                    }
                }
            } }
            item { GmailPasteCard(container) }
        }
    }
}

@Composable
private fun GmailPasteCard(container: AppContainer) {
    val scope = rememberCoroutineScope()
    var url by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<String?>(null) }
    var auth by remember { mutableStateOf<String?>(null) }
    MsCard {
        MsKicker("Gmail")
        MsMeta("Google signs you in in a browser. This app cannot keep that cookie, so after you approve access, paste the address Google sent you back to here.")
        if (!auth.isNullOrBlank()) MsMeta(auth!!)
        if (!msg.isNullOrBlank()) androidx.compose.material3.Text(msg!!, color = LocalMsColors.current.bad)
        MsGhost("Get a connect link") {
            scope.launch {
                try {
                    val r = withContext(Dispatchers.IO) { container.api.post("/api/gmail/connect", org.json.JSONObject().put("paste", true)) }
                    auth = r.optString("url").ifEmpty { r.optString("auth_url").ifEmpty { r.optString("message").ifEmpty { "Open the web Settings page to connect Gmail if no link appears." } } }
                    msg = null
                } catch (e: Exception) { msg = e.message }
            }
        }
        MsField("Address Google sent you back to", url, { url = it })
        MsBtn("Paste and connect", enabled = url.isNotBlank()) {
            scope.launch {
                try {
                    withContext(Dispatchers.IO) { container.api.post("/api/gmail/paste", org.json.JSONObject().put("url", url.trim())) }
                    msg = "Gmail connected"
                } catch (e: Exception) { msg = e.message }
            }
        }
    }
}

@Composable
fun ScansScreen(container: AppContainer, tick: Int, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var libs by remember { mutableStateOf(listOf<JSONObject>()) }
    var loading by remember { mutableStateOf(true) }
    var err by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(tick) {
        loading = true
        try {
            val raw = withContext(Dispatchers.IO) { container.api.getText("/api/libraries") }
            val arr = if (raw.trim().startsWith("[")) JSONArray(raw) else JSONObject(raw).optJSONArray("libraries") ?: JSONArray()
            libs = (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
        } catch (e: Exception) { err = e.message } finally { loading = false }
    }
    MsState(loading, err, onRetry = reload) {
        LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
            if (libs.isEmpty()) item { MsCard { MsMeta("No libraries to scan.") } }
            items(libs.size) { i ->
                val l = libs[i]
                val st = l.optJSONObject("scan")
                val state = st?.optString("state") ?: "idle"
                MsCard {
                    MsTitle(l.optString("name"))
                    MsMeta(state + if (st != null) " · ${st.optInt("done")}/${st.optInt("total")}" else "")
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                        if (state == "scanning" || state == "queued") {
                            MsGhost("Cancel") {
                                scope.launch {
                                    try { withContext(Dispatchers.IO) { container.api.post("/api/libraries/${l.optInt("id")}/scan/cancel") }; reload() } catch (_: Exception) {}
                                }
                            }
                        } else {
                            MsGhost("Scan now") {
                                scope.launch {
                                    try { withContext(Dispatchers.IO) { container.api.post("/api/libraries/${l.optInt("id")}/scan") }; reload() } catch (_: Exception) {}
                                }
                            }
                            MsGhost("Full rescan") {
                                scope.launch {
                                    try { withContext(Dispatchers.IO) { container.api.post("/api/libraries/${l.optInt("id")}/scan?full=true") }; reload() } catch (_: Exception) {}
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
