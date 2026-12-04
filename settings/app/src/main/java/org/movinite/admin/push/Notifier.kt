package org.movinite.admin.push

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import org.movinite.admin.AdminApp
import org.movinite.admin.MainActivity
import org.movinite.admin.R
import org.movinite.admin.data.PushEvent
import org.movinite.admin.data.PushKinds

object Notifier {
    fun show(ctx: Context, ev: PushEvent, enabled: Map<String, Boolean>) {
        if (!PushKinds.enabled(ev.kind, enabled)) return
        val app = ctx.applicationContext
        val i = Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val pi = PendingIntent.getActivity(
            app, ev.id.hashCode(), i,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val n = NotificationCompat.Builder(app, AdminApp.CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(ev.title)
            .setContentText(ev.body)
            .setContentIntent(pi)
            .setAutoCancel(true)
            .setStyle(NotificationCompat.BigTextStyle().bigText(ev.body))
            .build()
        try {
            NotificationManagerCompat.from(app).notify(ev.id.hashCode(), n)
        } catch (_: SecurityException) { /* permission not granted */ }
    }
}
