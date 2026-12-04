package org.movinite.admin.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import org.movinite.admin.AppContainer
import org.movinite.admin.data.ApiException
import org.movinite.admin.data.ActivityFormat
import org.movinite.admin.data.DashboardFields
import org.movinite.admin.data.PushKinds
import org.movinite.admin.data.ServerSession
import org.movinite.admin.ui.*
import org.movinite.admin.ui.theme.LocalMsColors

private suspend fun loadDashboard(c: AppContainer): JSONObject = withContext(Dispatchers.IO) {
    try {
        c.api.getJson("/api/settings/dashboard")
    } catch (e: ApiException) {
        if (e.code != 404) throw e
        val sys = try { c.api.getJson("/api/system") } catch (_: Exception) { JSONObject() }
        val st = try { c.api.getJson("/api/system/status") } catch (_: Exception) { JSONObject() }
        val now = try { c.api.getJson("/api/admin/activity/now") } catch (_: Exception) { JSONObject() }
        val hw = try { c.api.getJson("/api/hw") } catch (_: Exception) { JSONObject() }
        JSONObject()
            .put("system", sys)
            .put("status", st)
            .put("now", now)
            .put("hw", hw)
    }
}

@Composable
fun DashboardScreen(container: AppContainer, tick: Int, go: (String) -> Unit, reload: () -> Unit) {
    val c = LocalMsColors.current
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var data by remember { mutableStateOf<JSONObject?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(tick) {
        loading = true; error = null
        try { data = loadDashboard(container) } catch (e: Exception) { error = e.message } finally { loading = false }
    }
    MsState(loading, error, onRetry = reload) {
        val d = data ?: JSONObject()
        val streams = DashboardFields.nowPlaying(d)
        val cpu = DashboardFields.cpu(d)
        val gpu = DashboardFields.gpu(d)
        val free = DashboardFields.freeGb(d)
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp, top = 4.dp)) {
            item { Text("Home is ${if (error == null) "connected" else "unreachable"}", color = c.text, fontWeight = FontWeight.Bold, fontSize = 26.sp) }
            item {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    container.sessions.all().take(2).forEach { s ->
                        val sel = s.url == container.sessions.active()?.url
                        MsCard(Modifier.weight(1f).then(if (sel) Modifier else Modifier)) {
                            MsTitle(s.label())
                            MsMeta(s.host())
                            MsMeta(if (sel) "This phone · Admin" else "Tap to switch · ${if (s.isAdmin) "Admin" else "Signed in"}")
                        }
                    }
                }
            }
            item {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    metric("CPU", cpu, Modifier.weight(1f))
                    metric("GPU", if (gpu.isBlank() || gpu == "—") "Off" else gpu, Modifier.weight(1f))
                    metric("Free", if (free == "—") "—" else "$free GB", Modifier.weight(1f))
                }
            }
            item {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        qa("Scan all", Icons.Default.PlaylistPlay, Modifier.weight(1f)) { go("scans") }
                        qa("Add library", Icons.Default.Add, Modifier.weight(1f)) { go("libraries") }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        qa("Invite someone", Icons.Default.Mail, Modifier.weight(1f)) { go("users") }
                        qa("Invite a server", Icons.Default.Share, Modifier.weight(1f)) { go("invite-server") }
                    }
                }
            }
            item {
                MsCard {
                    MsKicker("Now playing")
                    if (streams.length() == 0) {
                        MsMeta("No one is watching right now.")
                    } else {
                        for (i in 0 until streams.length()) {
                            val it = streams.optJSONObject(i) ?: continue
                            val title = DashboardFields.playTitle(it)
                            val who = DashboardFields.playWho(it)
                            val mode = DashboardFields.playMode(it)
                            MsRow(title, listOf(who, mode).filter { it.isNotBlank() }.joinToString(" · ")) {
                                MsGhost("Stop", danger = true) {
                                    scope.launch {
                                        try {
                                            withContext(Dispatchers.IO) {
                                                container.api.post("/api/admin/activity/stop", ActivityFormat.stopBody(it))
                                            }
                                            reload()
                                        } catch (_: Exception) {}
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun metric(label: String, value: String, modifier: Modifier) {
    val c = LocalMsColors.current
    Column(
        modifier.clip(RoundedCornerShape(12.dp)).backgroundTile(),
        horizontalAlignment = Alignment.Start,
    ) {
        MsCard {
            Text(value, color = c.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
            MsMeta(label)
        }
    }
}

@Composable
private fun Modifier.backgroundTile() = this

@Composable
private fun qa(label: String, icon: ImageVector, modifier: Modifier, onClick: () -> Unit) {
    val c = LocalMsColors.current
    Row(
        modifier
            .clip(RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .semantics { contentDescription = label },
    ) {
        MsCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(icon, contentDescription = null, tint = c.acc2, modifier = Modifier.size(22.dp))
                Spacer(Modifier.width(10.dp))
                Text(label, color = c.text, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp)
            }
        }
    }
}

@Composable
fun MoreScreen(session: ServerSession?, go: (String) -> Unit) {
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
        item { MsCard {
            moreRow("Users and invites", "People, roles, invite links", Icons.Default.People) { go("users") }
            moreRow("Transcoding", "Hardware, HDR, caches", Icons.Default.Memory) { go("transcoding") }
            moreRow("Metadata", "TMDB key and matches", Icons.Default.Movie) { go("metadata") }
            moreRow("Downloads", "Offline limits and devices", Icons.Default.Download) { go("downloads") }
            moreRow("Email", "Invites and password reset", Icons.Default.AlternateEmail) { go("email") }
            moreRow("Scans", "Progress and logs", Icons.Default.ManageSearch) { go("scans") }
            moreRow("System", "Status and playback problems", Icons.Default.Settings) { go("system") }
        } }
        item { Spacer(Modifier.height(12.dp)) }
        item { MsCard {
            moreRow("Notifications", "Alerts from this server", Icons.Default.Notifications) { go("notifications") }
            moreRow("Poster Sounds", "On this device", Icons.Default.VolumeUp) { go("sounds") }
            moreRow("My account", session?.username ?: "", Icons.Default.Person) { go("account") }
        } }
    }
}

@Composable
private fun moreRow(title: String, meta: String, icon: ImageVector, onClick: () -> Unit) {
    val c = LocalMsColors.current
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 10.dp)
            .semantics { contentDescription = title },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, contentDescription = null, tint = c.acc2, modifier = Modifier.size(22.dp))
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) { MsTitle(title); MsMeta(meta) }
        Icon(Icons.Default.ChevronRight, contentDescription = null, tint = c.muted)
    }
}

@Composable
fun NotificationsScreen(container: AppContainer, onRequest: () -> Unit) {
    var fg by remember { mutableStateOf(container.keepAlertsInBackground()) }
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            MsCard {
                Text("MOXMUS Settings can alert you when a shared server goes down, a disk is low, someone accepts an invite, or a playback problem is reported. Alerts stay on your server — nothing is sent through Google.", modifier = Modifier.padding(bottom = 8.dp), color = LocalMsColors.current.muted, fontSize = 13.5.sp)
                MsGhost("Allow notifications", onClick = onRequest)
            }
        }
        item {
            MsCard {
                MsToggle("Keep listening in the background", "A low-power notification stays up so alerts arrive while the app is closed. The app also checks every 15 minutes.", fg) {
                    fg = it; container.setKeepAlertsInBackground(it)
                }
            }
        }
        item {
            MsCard {
                MsKicker("Alert types")
                PushKinds.ALL.forEach { (k, label) ->
                    var on by remember(k) { mutableStateOf(container.notificationEnabled(k)) }
                    MsToggle(label, "From this server", on) { v -> on = v; container.setNotificationEnabled(k, v) }
                }
            }
        }
    }
}

@Composable
fun AccountScreen(container: AppContainer, onSignOut: () -> Unit) {
    val c = LocalMsColors.current
    val s = container.sessions.active() ?: return
    var intro by remember { mutableStateOf(false) }
    var credits by remember { mutableStateOf(false) }
    var email by remember { mutableStateOf("") }
    var sessions by remember { mutableStateOf(listOf<JSONObject>()) }
    var err by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(s.url) {
        try {
            val me = withContext(Dispatchers.IO) { container.api.getJson("/api/me") }
            intro = me.optBoolean("auto_skip_intro")
            credits = me.optBoolean("auto_skip_credits")
            email = me.optString("email")
            val arr = try { withContext(Dispatchers.IO) { container.api.getArray("/api/me/sessions") } } catch (_: Exception) { JSONArray() }
            sessions = (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
        } catch (e: Exception) { err = e.message }
    }
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
        item { MsCard { MsTitle(s.username); MsMeta("Admin · ${s.label()}" + if (email.isNotBlank()) " · $email" else "") } }
        item { MsCard {
            MsKicker("Playback for your account")
            MsToggle("Auto-skip intros", "Saved on every device", intro) { v ->
                intro = v
                scope.launch { try { withContext(Dispatchers.IO) { container.api.put("/api/me/prefs", JSONObject().put("auto_skip_intro", if (v) 1 else 0)) } } catch (_: Exception) {} }
            }
            MsToggle("Auto-skip credits", "Opens Up Next when credits start", credits) { v ->
                credits = v
                scope.launch { try { withContext(Dispatchers.IO) { container.api.put("/api/me/prefs", JSONObject().put("auto_skip_credits", if (v) 1 else 0)) } } catch (_: Exception) {} }
            }
        } }
        item { MsCard {
            MsKicker("Signed-in devices")
            if (sessions.isEmpty()) MsMeta("Only this phone is signed in here.")
            sessions.forEach { d ->
                MsRow(d.optString("device").ifEmpty { d.optString("name").ifEmpty { "Device" } }, d.optString("when").ifEmpty { d.optString("last_seen") })
            }
        } }
        item { if (!err.isNullOrBlank()) Text(err!!, color = c.bad) }
        item { MsMeta("App ${org.movinite.admin.BuildConfig.VERSION_NAME} · Server ${s.serverVersion.ifBlank { "—" }} · ${s.label()}") }
        item { MsGhost("Sign out of Settings", modifier = Modifier.fillMaxWidth(), danger = true, onClick = onSignOut) }
    }
}

@Composable
fun PosterSoundsScreen(container: AppContainer) {
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        MsCard {
            MsMeta("Poster sounds are saved in the player app and the web browser, not on the server, so this app cannot change them yet. Open the player to turn them on or off.")
        }
    }
}
