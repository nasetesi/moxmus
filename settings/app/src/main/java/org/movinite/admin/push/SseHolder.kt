package org.movinite.admin.push

import android.content.Context
import org.movinite.admin.AppContainer
import org.movinite.admin.data.PushKinds
import java.util.concurrent.atomic.AtomicBoolean

object SseHolder {
    private val running = AtomicBoolean(false)
    @Volatile private var thread: Thread? = null

    fun start(container: AppContainer, ctx: Context) {
        val appCtx = ctx.applicationContext
        if (!running.compareAndSet(false, true)) return
        val s = container.sessions.active()
        if (s == null || !s.isAdmin) { running.set(false); return }
        thread = Thread({
            try {
                while (running.get()) {
                    val since = container.eventsSince()
                    val path = buildString {
                        append("/api/push/stream?device_id=").append(container.deviceId)
                        if (since > 0) append("&since=").append(since)
                    }
                    val lastId = if (since > 0) since.toString() else null
                    try {
                        container.api.readSse(path, lastId, { !running.get() }) { data ->
                            PushKinds.parseEvents(data).forEach { ev ->
                                if (ev.idNum > 0) container.setEventsSince(ev.idNum)
                                Notifier.show(appCtx, ev, container.allNotificationPrefs())
                            }
                        }
                    } catch (_: Exception) { }
                    if (running.get()) {
                        try { Thread.sleep(2000) } catch (_: InterruptedException) { break }
                    }
                }
            } finally {
                running.set(false)
            }
        }, "movinite-sse").also { it.start() }
    }

    fun stop() {
        running.set(false)
        thread?.interrupt()
        thread = null
    }
}
