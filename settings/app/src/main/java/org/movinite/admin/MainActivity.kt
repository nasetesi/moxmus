package org.movinite.admin

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.view.WindowCompat
import org.movinite.admin.data.Destinations
import org.movinite.admin.push.PushForegroundService
import org.movinite.admin.push.SseHolder
import org.movinite.admin.ui.AppRoot
import org.movinite.admin.ui.theme.MoviniteTheme

class MainActivity : ComponentActivity() {
    private var dest by mutableStateOf(Destinations.HOME)
    private var server by mutableStateOf<String?>(null)
    private var code by mutableStateOf<String?>(null)
    private var intentSeq by mutableStateOf(0)

    private val notifPerm = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        applyIntent(intent)
        val app = application as AdminApp
        setContent {
            MoviniteTheme {
                AppRoot(
                    container = app.container,
                    incomingDest = dest,
                    incomingServer = server,
                    incomingCode = code,
                    intentSeq = intentSeq,
                    onRequestNotifications = { requestNotif() },
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        applyIntent(intent)
    }

    override fun onStart() {
        super.onStart()
        val c = (application as AdminApp).container
        SseHolder.start(c, this)
        if (c.keepAlertsInBackground()) PushForegroundService.start(this)
    }

    override fun onStop() {
        SseHolder.stop()
        if (!(application as AdminApp).container.keepAlertsInBackground()) {
            PushForegroundService.stop(this)
        }
        super.onStop()
    }

    private fun applyIntent(i: Intent?) {
        dest = Destinations.normalize(i?.getStringExtra(Destinations.EXTRA_DESTINATION))
        server = i?.getStringExtra(Destinations.EXTRA_SERVER)
        code = i?.getStringExtra(Destinations.EXTRA_CODE)
        intentSeq++
    }

    private fun requestNotif() {
        if (Build.VERSION.SDK_INT >= 33) notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
    }
}
