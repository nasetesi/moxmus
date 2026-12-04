package org.movinite.admin.data

import android.content.Context

/** Stable Settings-app device_id, created before Application.onCreate if the provider is queried first. */
object DeviceIdStore {
    const val PREFS = "movinite_settings"
    const val KEY = "device_id"

    @Synchronized
    fun getOrCreate(ctx: Context): String {
        val p = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        var id = p.getString(KEY, "") ?: ""
        if (!DeviceIds.isValid(id)) {
            id = DeviceIds.newId()
            p.edit().putString(KEY, id).apply()
        }
        return id
    }
}
