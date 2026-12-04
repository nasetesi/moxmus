package org.movinite.admin.ui.screens

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.movinite.admin.R
import org.movinite.admin.data.AdminGate
import org.movinite.admin.ui.MsBtn
import org.movinite.admin.ui.MsCard
import org.movinite.admin.ui.MsField
import org.movinite.admin.ui.MsGhost
import org.movinite.admin.ui.MsKicker
import org.movinite.admin.ui.theme.LocalMsColors

@Composable
fun SignInScreen(
    initialServer: String,
    error: String?,
    busy: Boolean,
    onLogin: (String, String, String) -> Unit,
    onSetup: () -> Unit,
) {
    val c = LocalMsColors.current
    var server by remember { mutableStateOf(initialServer) }
    var user by remember { mutableStateOf("") }
    var pass by remember { mutableStateOf("") }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(24.dp))
        Image(
            painterResource(R.drawable.logo_mark),
            contentDescription = "MOXMUS",
            modifier = Modifier.size(72.dp),
        )
        Text("MOXMUS Settings", color = c.text, fontWeight = FontWeight.Bold, fontSize = 22.sp, modifier = Modifier.padding(top = 14.dp))
        Text("Administration for your servers", color = c.muted, fontSize = 13.5.sp, modifier = Modifier.padding(top = 4.dp, bottom = 22.dp))
        MsField("Server address", server, { server = it })
        MsField("Username or email", user, { user = it })
        MsField("Password", pass, { pass = it }, password = true)
        if (!error.isNullOrBlank()) Text(error, color = c.bad, modifier = Modifier.padding(bottom = 8.dp).fillMaxWidth())
        MsBtn(if (busy) "Signing in…" else "Sign in", modifier = Modifier.fillMaxWidth(), enabled = !busy && server.isNotBlank() && user.isNotBlank() && pass.isNotBlank()) { onLogin(server, user, pass) }
        Spacer(Modifier.height(10.dp))
        MsGhost("This server isn't set up yet", modifier = Modifier.fillMaxWidth(), onClick = onSetup)
        Text(
            "If you opened this from MOXMUS Player, a sign-in code is sent automatically. You can also sign in with your password.",
            color = c.muted, fontSize = 12.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 16.dp),
        )
    }
}

@Composable
fun SetupScreen(
    initialServer: String,
    error: String?,
    busy: Boolean,
    onCreate: (String, String, String) -> Unit,
    onBack: () -> Unit,
) {
    val c = LocalMsColors.current
    var server by remember { mutableStateOf(initialServer) }
    var user by remember { mutableStateOf("") }
    var pass by remember { mutableStateOf("") }
    var pass2 by remember { mutableStateOf("") }
    var localErr by remember { mutableStateOf<String?>(null) }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Image(painterResource(R.drawable.logo_mark), contentDescription = "MOXMUS", modifier = Modifier.size(72.dp).padding(top = 8.dp))
        Text("Set up this server", color = c.text, fontWeight = FontWeight.Bold, fontSize = 22.sp, modifier = Modifier.padding(top = 14.dp))
        Text("Create the administrator. This step lives only in MOXMUS Settings.", color = c.muted, fontSize = 13.5.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 6.dp, bottom = 18.dp))
        MsField("Server address", server, { server = it })
        MsField("Username", user, { user = it })
        MsField("Password", pass, { pass = it }, password = true)
        MsField("Repeat password", pass2, { pass2 = it }, password = true)
        val e = localErr ?: error
        if (!e.isNullOrBlank()) Text(e, color = c.bad, modifier = Modifier.padding(bottom = 8.dp).fillMaxWidth())
        Text("At least 8 characters. Letters, digits, and . _ @ - in the username.", color = c.muted, fontSize = 12.sp, modifier = Modifier.padding(bottom = 12.dp).fillMaxWidth())
        MsBtn(if (busy) "Creating…" else "Create administrator", modifier = Modifier.fillMaxWidth(), enabled = !busy) {
            localErr = when {
                pass != pass2 -> "Passwords do not match"
                pass.length < 8 -> "Password must be at least 8 characters"
                else -> null
            }
            if (localErr == null) onCreate(server, user, pass)
        }
        Spacer(Modifier.height(10.dp))
        MsGhost("Back", modifier = Modifier.fillMaxWidth(), onClick = onBack)
    }
}

@Composable
fun AdminOnlyScreen(username: String, server: String, onSignOut: () -> Unit) {
    val c = LocalMsColors.current
    Column(Modifier.fillMaxSize().padding(28.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        MsCard {
            MsKicker("Signed in as $username")
            Text(AdminGate.TITLE, color = c.text, fontWeight = FontWeight.Bold, fontSize = 20.sp, modifier = Modifier.padding(top = 8.dp).semantics { contentDescription = AdminGate.TITLE })
            Text(AdminGate.BODY + if (server.isNotBlank()) " ($server)" else "", color = c.muted, modifier = Modifier.padding(top = 8.dp, bottom = 16.dp))
            MsBtn("Sign out", modifier = Modifier.fillMaxWidth(), onClick = onSignOut)
        }
    }
}
