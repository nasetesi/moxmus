package org.movinite.admin.work

import android.content.Context
import androidx.work.Worker
import androidx.work.WorkerParameters
import org.movinite.admin.AdminApp
import org.movinite.admin.data.PushKinds
import org.movinite.admin.push.Notifier

class PushPollWorker(ctx: Context, params: WorkerParameters) : Worker(ctx, params) {
    override fun doWork(): Result {
        val app = applicationContext as? AdminApp ?: return Result.success()
        val c = app.container
        val s = c.sessions.active() ?: return Result.success()
        if (!s.isAdmin) return Result.success()
        return try {
            var since = c.eventsSince()
            var loops = 0
            var more: Boolean
            do {
                val first = since == 0L
                val path = if (since > 0)
                    "/api/push/events?device_id=${c.deviceId}&since=$since"
                else
                    "/api/push/events?device_id=${c.deviceId}"
                val page = PushKinds.parsePage(c.api.getText(path))
                if (page.cursor > 0) c.setEventsSince(page.cursor)
                if (!first) {
                    page.events.forEach { ev ->
                        Notifier.show(applicationContext, ev, c.allNotificationPrefs())
                    }
                }
                since = if (page.cursor > 0) page.cursor else since
                more = page.more && !first
                loops++
            } while (more && loops < 8)
            Result.success()
        } catch (_: Exception) {
            Result.retry()
        }
    }
}
