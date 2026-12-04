package org.movinite.admin

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build

class AdminApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        if (Build.VERSION.SDK_INT >= 26) {
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_ID,
                    getString(R.string.notif_channel),
                    NotificationManager.IMPORTANCE_DEFAULT,
                ).apply { description = getString(R.string.notif_channel_desc) }
            )
        }
        if (container.sessions.active() != null) container.schedulePoll()
    }

    companion object {
        const val CHANNEL_ID = "movinite_settings_alerts"
    }
}
