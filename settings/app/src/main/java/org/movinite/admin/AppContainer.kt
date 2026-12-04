package org.movinite.admin

import android.content.Context
import android.os.Build
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import org.json.JSONObject
import org.movinite.admin.data.ApiClient
import org.movinite.admin.data.DeviceIds
import org.movinite.admin.data.MemorySessions
import org.movinite.admin.data.PushKinds
import org.movinite.admin.data.ServerSession
import org.movinite.admin.data.Urls
import org.movinite.admin.work.PushPollWorker
import java.util.concurrent.TimeUnit

class AppContainer(ctx: Context) {
    private val app = ctx.applicationContext
    val prefs = app.getSharedPreferences("movinite_settings", Context.MODE_PRIVATE)
    val sessions = MemorySessions()
    val api = ApiClient(base = "")
    val deviceId: String
    val deviceName: String = "${Build.MANUFACTURER} ${Build.MODEL}".trim()

    init {
        deviceId = org.movinite.admin.data.DeviceIdStore.getOrCreate(app)
        prefs.getString("sessions_json", null)?.let {
            try { sessions.load(JSONObject(it)) } catch (_: Exception) {}
        }
        applyActive()
    }

    fun applyActive() {
        val s = sessions.active()
        api.base = s?.url ?: ""
        api.token = s?.token
    }

    fun persist() {
        prefs.edit().putString("sessions_json", sessions.toJson().toString()).apply()
        applyActive()
    }

    fun upsert(s: ServerSession) {
        sessions.upsert(s)
        persist()
        registerPush()
        schedulePoll()
    }

    fun select(url: String) {
        sessions.select(url)
        persist()
    }

    fun signOutActive() {
        sessions.active()?.url?.let { sessions.remove(it) }
        persist()
    }

    fun notificationEnabled(kind: String): Boolean =
        prefs.getBoolean("notif_$kind", true)

    fun setNotificationEnabled(kind: String, on: Boolean) {
        prefs.edit().putBoolean("notif_$kind", on).apply()
        Thread({ registerPush() }, "push-register").start()
    }

    fun allNotificationPrefs(): Map<String, Boolean> =
        PushKinds.KEYS.associateWith { notificationEnabled(it) }

    fun keepAlertsInBackground(): Boolean = prefs.getBoolean("notif_foreground", false)

    fun setKeepAlertsInBackground(on: Boolean) {
        prefs.edit().putBoolean("notif_foreground", on).apply()
        Thread({ registerPush() }, "push-register").start()
    }

    fun eventsSince(): Long = prefs.getLong("push_since", 0L)

    fun setEventsSince(ts: Long) {
        if (ts > eventsSince()) prefs.edit().putLong("push_since", ts).apply()
    }

    fun registerPush() {
        val s = sessions.active() ?: return
        if (!s.isAdmin) return
        try {
            val kinds = org.json.JSONArray()
            allNotificationPrefs().forEach { (k, on) -> if (on) kinds.put(k) }
            api.post(
                "/api/push/register",
                JSONObject()
                    .put("device_id", deviceId)
                    .put("kinds", kinds)
                    .put("transport", if (keepAlertsInBackground()) "sse" else "poll")
                    .put("name", deviceName),
            )
        } catch (_: Exception) { /* 2.7.5 has no push API */ }
    }

    fun schedulePoll() {
        val req = PeriodicWorkRequestBuilder<PushPollWorker>(15, TimeUnit.MINUTES)
            .build()
        WorkManager.getInstance(app).enqueueUniquePeriodicWork(
            "movinite-push-poll",
            ExistingPeriodicWorkPolicy.UPDATE,
            req,
        )
    }
}
