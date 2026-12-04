package org.movinite.admin.push

import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import androidx.core.app.NotificationCompat
import org.movinite.admin.AdminApp
import org.movinite.admin.R

class PushForegroundService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val n = NotificationCompat.Builder(this, AdminApp.CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(getString(R.string.app_name))
            .setContentText("Listening for server alerts")
            .setOngoing(true)
            .setSilent(true)
            .build()
        startForeground(1, n)
        val app = application as AdminApp
        SseHolder.start(app.container, this)
        return START_STICKY
    }

    override fun onDestroy() {
        SseHolder.stop()
        super.onDestroy()
    }

    companion object {
        fun start(ctx: Context) {
            val i = Intent(ctx, PushForegroundService::class.java)
            androidx.core.content.ContextCompat.startForegroundService(ctx, i)
        }
        fun stop(ctx: Context) {
            ctx.stopService(Intent(ctx, PushForegroundService::class.java))
        }
    }
}
