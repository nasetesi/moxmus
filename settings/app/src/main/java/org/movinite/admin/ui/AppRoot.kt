package org.movinite.admin.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.movinite.admin.AppContainer
import org.movinite.admin.data.*
import org.movinite.admin.ui.screens.*
import org.movinite.admin.ui.theme.LocalMsColors

@Composable
fun AppRoot(
    container: AppContainer,
    incomingDest: String,
    incomingServer: String?,
    incomingCode: String?,
    intentSeq: Int,
    onRequestNotifications: () -> Unit,
) {
    val c = LocalMsColors.current
    val scope = rememberCoroutineScope()
    var route by remember { mutableStateOf("splash") }
    var err by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var switcher by remember { mutableStateOf(false) }
    var tick by remember { mutableStateOf(0) }
    val session = container.sessions.active()
    val nav = remember { NavBackStack("splash") }

    fun go(r: String) {
        nav.go(r)
        route = nav.current()
        err = null
    }

    fun goBack() {
        if (nav.back()) {
            route = nav.current()
            err = null
        }
    }

    BackHandler(enabled = nav.canGoBack()) { goBack() }

    fun initials(): String {
        val u = session?.username ?: return ""
        return u.take(2).uppercase()
    }

    suspend fun redeem(server: String, code: String) {
        busy = true; err = null
        try {
            withContext(Dispatchers.IO) {
                val api = ApiClient(Urls.normalize(server))
                val r = api.post("/api/handoff/redeem", Handoff.redeemBody(code, container.deviceId, container.deviceName))
                val parsed = Handoff.parseRedeem(r) ?: throw ApiException(400, "The server did not return a sign-in token")
                container.upsert(
                    ServerSession(
                        url = Urls.normalize(server),
                        name = parsed.serverName,
                        token = parsed.token,
                        username = parsed.username,
                        isAdmin = parsed.isAdmin,
                        userId = parsed.userId,
                        serverVersion = parsed.serverVersion,
                    )
                )
            }
            onRequestNotifications()
            go(if (!container.sessions.active()!!.isAdmin) "admin-only" else Routes.fromDestination(incomingDest).let { if (it == "setup") "home" else it })
        } catch (e: Exception) {
            err = e.message
            go("signin")
        } finally { busy = false }
    }

    suspend fun passwordLogin(server: String, user: String, pass: String) {
        busy = true; err = null
        try {
            withContext(Dispatchers.IO) {
                val api = ApiClient(Urls.normalize(server))
                val r = api.post("/api/login", JSONObject().put("username", user).put("password", pass))
                val token = r.optString("token")
                if (token.isBlank()) throw ApiException(401, "No sign-in token from the server")
                api.token = token
                val me = try { api.getJson("/api/me") } catch (_: Exception) { JSONObject() }
                container.upsert(
                    ServerSession(
                        url = Urls.normalize(server),
                        name = me.optString("server_name"),
                        token = token,
                        username = me.optString("username", r.optString("username", user)),
                        isAdmin = Handoff.isAdminFrom(me) || Handoff.isAdminFrom(r),
                        userId = me.optInt("id"),
                        serverVersion = me.optString("version"),
                    )
                )
            }
            val s = container.sessions.active()!!
            onRequestNotifications()
            go(if (!s.isAdmin) "admin-only" else "home")
        } catch (e: Exception) {
            err = e.message
        } finally { busy = false }
    }

    LaunchedEffect(intentSeq) {
        val dest = Destinations.normalize(incomingDest)
        if (!incomingServer.isNullOrBlank() && !incomingCode.isNullOrBlank()) {
            redeem(incomingServer, incomingCode)
            return@LaunchedEffect
        }
        if (dest == Destinations.SETUP && !incomingServer.isNullOrBlank()) {
            go("setup")
            return@LaunchedEffect
        }
        val s = container.sessions.active()
        when {
            s == null && dest == Destinations.SETUP -> go("setup")
            s == null -> go("signin")
            !s.isAdmin -> go("admin-only")
            dest == Destinations.SHARE -> go("add-share")
            else -> go(Routes.fromDestination(dest))
        }
    }

    val tabs = setOf("home", "libraries", "activity", "sharing", "more")
    val showChrome = route in tabs || route in setOf("account", "system", "users", "transcoding", "metadata", "downloads", "email", "scans", "sounds", "notifications", "add-share", "invite-server")

    Column(
        Modifier
            .fillMaxSize()
            .background(c.bg)
            .statusBarsPadding()
            .edgeSwipeBack(enabled = nav.shouldHandleEdgeSwipe()) { goBack() }
    ) {
        if (showChrome && session != null) {
            val title = when (route) {
                "home" -> "MOXMUS Settings"
                "libraries" -> "Libraries"
                "activity" -> "Activity"
                "sharing" -> "Sharing"
                "more" -> "More"
                "account" -> "My account"
                "system" -> "System"
                "users" -> "Users"
                "transcoding" -> "Transcoding"
                "metadata" -> "Metadata"
                "downloads" -> "Downloads"
                "email" -> "Email"
                "scans" -> "Scans"
                "sounds" -> "Poster Sounds"
                "notifications" -> "Notifications"
                "add-share" -> "Add to my server"
                "invite-server" -> "Invite a server"
                else -> "MOXMUS Settings"
            }
            val back = if (route !in tabs && nav.canGoBack()) ({ goBack() }) else null
            MsTopBar(title, session.label(), true, initials(), back) { switcher = true }
        }

        Box(Modifier.weight(1f).navigationBarsPadding()) {
            when (route) {
                "splash" -> MsState(true, null) {}
                "signin" -> SignInScreen(
                    initialServer = incomingServer ?: session?.url ?: "",
                    error = err,
                    busy = busy,
                    onLogin = { srv, u, p -> scope.launch { passwordLogin(srv, u, p) } },
                    onSetup = { go("setup") },
                )
                "setup" -> SetupScreen(
                    initialServer = incomingServer ?: "",
                    error = err,
                    busy = busy,
                    onCreate = { srv, user, pass ->
                        scope.launch {
                            busy = true; err = null
                            try {
                                withContext(Dispatchers.IO) {
                                    val api = ApiClient(Urls.normalize(srv))
                                    api.post("/api/setup", JSONObject().put("username", user).put("password", pass))
                                }
                                passwordLogin(srv, user, pass)
                            } catch (e: Exception) { err = e.message; busy = false }
                        }
                    },
                    onBack = { goBack() },
                )
                "admin-only" -> AdminOnlyScreen(session?.username ?: "", session?.label() ?: "") {
                    container.signOutActive(); go("signin")
                }
                "home" -> DashboardScreen(container, tick, { go(it) }, { tick++ })
                "libraries" -> LibrariesScreen(container, tick) { tick++ }
                "activity" -> ActivityScreen(container, tick) { tick++ }
                "sharing" -> SharingScreen(container, tick, { go("invite-server") }, { go("add-share") }) { tick++ }
                "more" -> MoreScreen(session, { go(it) })
                "users" -> UsersScreen(container, tick) { tick++ }
                "transcoding" -> TranscodingScreen(container, tick) { tick++ }
                "system" -> SystemScreen(container, tick) { tick++ }
                "account" -> AccountScreen(container) { container.signOutActive(); go("signin") }
                "metadata" -> MetadataScreen(container, tick) { tick++ }
                "downloads" -> DownloadsScreen(container, tick) { tick++ }
                "email" -> EmailScreen(container, tick) { tick++ }
                "scans" -> ScansScreen(container, tick) { tick++ }
                "sounds" -> PosterSoundsScreen(container)
                "notifications" -> NotificationsScreen(container, onRequestNotifications)
                "invite-server" -> InviteServerScreen(container, tick) { go("sharing"); tick++ }
                "add-share" -> AddShareScreen(container, incomingCode) { go("sharing"); tick++ }
            }
        }
        if (route in tabs) MsBottomBar(route) { go(it) }
    }

    if (switcher) {
        AlertDialog(
            onDismissRequest = { switcher = false },
            title = { Text("Your servers") },
            text = {
                Column {
                    container.sessions.all().forEach { s ->
                        MsRow(s.label(), "${s.host()} · ${s.username}", onClick = {
                            container.select(s.url)
                            switcher = false
                            if (!s.isAdmin) go("admin-only") else { tick++; go(if (route in tabs) route else "home") }
                        })
                    }
                    MsRow("Add a server", "Sign in with a password", onClick = { switcher = false; go("signin") })
                }
            },
            confirmButton = { TextButton(onClick = { switcher = false }) { Text("Close") } },
        )
    }
}
